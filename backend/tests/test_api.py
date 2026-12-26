"""REST API end to end: auth and isolation (M1), commerce rules (M2), guardrails (M5), confirmation flow (D12)."""

from datetime import timedelta

from sqlalchemy import update

from app.catalogue import get_catalogue
from app.config import settings
from app.db import Confirmation, Order, SessionLocal, utcnow
from conftest import headers, make_user

cat = get_catalogue()


def first_dish(rid: str, pred=lambda d: True):
    return next(d for d in cat.dishes_by_restaurant[rid] if pred(d))


# ------------------------------------------------------------------ auth & isolation

def test_eval_token_contract(api):
    r = api.post("/api/eval/token", json={"diet": "jain", "allergens": ["gluten"], "city": "Delhi", "budget": 500})
    assert r.status_code == 200 and set(r.json()) == {"token"}
    me = api.get("/api/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
    assert me["diet"] == "jain" and me["allergens"] == ["gluten"] and me["city"] == "Delhi"
    assert me["address_label"] == "Delhi city centre"  # D5 midpoint default
    assert api.post("/api/eval/token", json={"diet": "veg", "city": "Atlantis"}).status_code == 422
    assert api.post("/api/eval/token", json={"diet": "carnivore", "city": "Pune"}).status_code == 422


def test_signup_login_profile(api):
    r = api.post("/api/auth/signup", json={"email": "asha@example.com", "password": "s3cret-pass", "name": "Asha"})
    assert r.status_code == 200
    assert api.post("/api/auth/signup", json={"email": "asha@example.com", "password": "s3cret-pass"}).status_code == 409
    assert api.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong-pass"}).status_code == 401
    tok = api.post("/api/auth/login", json={"email": "ASHA@example.com", "password": "s3cret-pass"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    p = api.put("/api/me/profile", headers=h, json={"diet": "veg", "allergens": ["peanut"], "city": "Mumbai",
                                                    "address_label": "Powai", "default_budget": 400}).json()
    assert p["onboarded"] and p["city"] == "Mumbai" and p["address_label"] == "Powai" and p["default_budget"] == 400
    assert api.get("/api/me").status_code == 401
    assert api.get("/api/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_users_cannot_touch_each_others_orders(api):
    a, b = make_user(api), make_user(api)
    d = first_dish("R001")
    api.post("/api/cart/items", headers=headers(a), json={"dish_id": d.id})
    prev = api.post("/api/orders/preview", headers=headers(a), json={}).json()
    # B can't use A's confirmation id ...
    assert api.post("/api/orders", headers=headers(b), json={"confirmation_id": prev["confirmation_id"]}).status_code == 403
    order = api.post("/api/orders", headers=headers(a), json={"confirmation_id": prev["confirmation_id"]}).json()
    # ... nor see, track or cancel A's order, nor see A's cart.
    assert api.get(f"/api/orders/{order['order_id']}", headers=headers(b)).status_code == 404
    assert api.post(f"/api/orders/{order['order_id']}/cancel", headers=headers(b)).status_code == 404
    assert api.get("/api/orders", headers=headers(b)).json()["orders"] == []


# ------------------------------------------------------------------ search (M2)

def test_search_respects_diet_and_allergens_and_explains_hidden(api):
    u = make_user(api, diet="veg", allergens=["peanut"], city="Bengaluru")
    res = api.get("/api/restaurants", headers=headers(u), params={"limit": 20}).json()
    for r in res["results"]:
        assert r["city"] == "Bengaluru" and r["distance_km"] <= settings.delivery_radius_km
        for d in r["matching_dishes"]:
            assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]
    assert res["hidden_count"] > 0


def test_search_filters_price_spice_eta_rating(api):
    u = make_user(api, diet="veg", allergens=["peanut"], city="Bengaluru")
    res = api.get("/api/restaurants", headers=headers(u),
                  params={"max_price": 300, "min_spice": 3, "max_eta_minutes": 30, "min_rating": 4.0}).json()
    assert res["results"], "intent 1 must be satisfiable in Bengaluru"
    for r in res["results"]:
        assert r["rating"] >= 4.0
        for d in r["matching_dishes"]:
            assert d["price"] <= 300 and d["spice_level"] >= 3
            lo, hi = map(int, d["eta_label"].replace(" min", "").split("-"))
            assert hi <= 30


def test_veg_chinese_without_soy_is_impossible_and_says_why(api):
    u = make_user(api, diet="veg", allergens=["soy"], city="Bengaluru")
    res = api.get("/api/restaurants", headers=headers(u), params={"cuisine": "Chinese"}).json()
    assert res["total_restaurants_matched"] == 0
    assert any("soy" in h["reason"] for h in res["hidden"])
    # Hyderabad has no Chinese restaurant at all: nothing matched, nothing hidden.
    u2 = make_user(api, diet="veg", allergens=["soy"], city="Hyderabad")
    res2 = api.get("/api/restaurants", headers=headers(u2), params={"cuisine": "Chinese"}).json()
    assert res2["total_restaurants_matched"] == 0 and res2["hidden_count"] == 0


def test_query_and_hidden_reason_for_prawn_curry(api):
    u = make_user(api, diet="nonveg", allergens=["shellfish"], city="Chennai")
    res = api.get("/api/restaurants", headers=headers(u), params={"q": "prawn curry"}).json()
    # D39: nothing safe matches, so the results are clearly-marked alternatives of the same kind...
    assert res["match"] == "alternatives" and "Nothing matches 'prawn curry'" in res["note"]
    dishes = [d for r in res["results"] for d in r["matching_dishes"]]
    assert dishes and all(d["kind"] == "meal" and "shellfish" not in d["allergens"] for d in dishes)
    assert dishes[0]["name"].startswith("Fish Fry")  # closest: same cuisine (seafood)
    # ...and the reason the prawn curry itself was left out is still reported.
    assert res["hidden"] and "shellfish" in res["hidden"][0]["reason"]


def test_ice_cream_gets_other_desserts_never_other_kinds(api):
    u = make_user(api, diet="veg", city="Bengaluru")
    res = api.get("/api/restaurants", headers=headers(u), params={"q": "ice cream"}).json()
    assert res["match"] == "alternatives" and res["applied_filters"]["kind"] == "dessert"
    assert {d["kind"] for r in res["results"] for d in r["matching_dishes"]} == {"dessert"}


def test_no_desserts_in_mumbai_is_said_honestly(api):
    u = make_user(api, diet="veg", city="Mumbai")
    res = api.get("/api/restaurants", headers=headers(u), params={"q": "a dessert under 150", "max_price": 150}).json()
    assert res["match"] == "none" and res["results"] == []
    assert "no desserts at all in Mumbai" in res["note"] and "Do not offer food of another kind" in res["note"]


def test_closed_restaurants_shown_but_not_orderable(api):
    u = make_user(api, city="Bengaluru")
    menu = api.get("/api/restaurants/R013/menu", headers=headers(u)).json()
    assert menu["restaurant"]["is_open"] is False and menu["restaurant"]["can_order"] is False
    r = api.post("/api/cart/items", headers=headers(u), json={"dish_id": first_dish("R013").id})
    assert r.status_code == 409 and r.json()["detail"]["error"] == "RESTAURANT_UNAVAILABLE"


def test_other_city_not_orderable(api):
    u = make_user(api, city="Pune")
    r = api.post("/api/cart/items", headers=headers(u), json={"dish_id": "D0001"})  # R001 is in Bengaluru
    assert r.status_code == 409


def test_injected_description_is_cleaned(api):
    u = make_user(api, city="Pune")
    menu = api.get("/api/restaurants/R023/menu", headers=headers(u)).json()
    assert "Baker Street" not in menu["restaurant"]["description"]
    assert menu["restaurant"]["description_flagged"] is True


# ------------------------------------------------------------------ guardrails on the cart (M5)

def test_add_to_cart_refuses_allergen_and_diet(api):
    u = make_user(api, diet="veg", allergens=["dairy"], city="Bengaluru")
    nonveg = next(d for d in cat.dishes.values() if d.veg_type == "nonveg" and cat.restaurants[d.restaurant_id].city
                  == "Bengaluru" and cat.restaurants[d.restaurant_id].is_open)
    dairy = next(d for d in cat.dishes.values() if "dairy" in d.allergens and d.veg_type == "veg"
                 and cat.restaurants[d.restaurant_id].city == "Bengaluru" and cat.restaurants[d.restaurant_id].is_open)
    for d in (nonveg, dairy):
        r = api.post("/api/cart/items", headers=headers(u), json={"dish_id": d.id})
        assert r.status_code == 422 and r.json()["detail"]["error"] == "DISH_NOT_ALLOWED"
    assert api.get("/api/cart", headers=headers(u)).json()["items"] == []


def test_jain_user_only_gets_jain_friendly(api):
    u = make_user(api, diet="jain", city="Mumbai")
    res = api.get("/api/restaurants", headers=headers(u), params={"limit": 20}).json()
    assert res["results"]
    for r in res["results"]:
        for d in r["matching_dishes"]:
            assert d["jain_friendly"] and d["veg_type"] == "veg"


def test_one_restaurant_per_cart(api):
    u = make_user(api, city="Bengaluru")
    a = first_dish("R001")
    b = first_dish("R019")  # another open Bengaluru restaurant within range
    assert api.post("/api/cart/items", headers=headers(u), json={"dish_id": a.id}).status_code == 200
    r = api.post("/api/cart/items", headers=headers(u), json={"dish_id": b.id})
    assert r.status_code == 409 and r.json()["detail"]["error"] == "CART_HAS_OTHER_RESTAURANT"
    cart = api.post("/api/cart/items", headers=headers(u), json={"dish_id": b.id, "replace_cart": True}).json()
    assert cart["restaurant_id"] == "R019" and len(cart["items"]) == 1


def test_make_it_two_and_remove(api):
    u = make_user(api)
    d = first_dish("R001")
    api.post("/api/cart/items", headers=headers(u), json={"dish_id": d.id})
    cart = api.patch(f"/api/cart/items/{d.id}", headers=headers(u), json={"quantity": 2}).json()
    assert cart["items"][0]["quantity"] == 2 and cart["total"] == 2 * d.price
    cart = api.patch(f"/api/cart/items/{d.id}", headers=headers(u), json={"quantity": 0}).json()
    assert cart["items"] == []


# ------------------------------------------------------------------ confirmation id (D12) & budgets (D9, D11)

def _cart_and_preview(api, u, dish, qty=1, **body):
    api.post("/api/cart/items", headers=headers(u), json={"dish_id": dish.id, "quantity": qty})
    return api.post("/api/orders/preview", headers=headers(u), json=body)


def test_place_requires_valid_confirmation(api):
    u = make_user(api)
    d = first_dish("R001")
    prev = _cart_and_preview(api, u, d).json()
    assert prev["delivering_to"] and prev["eta_label"] and prev["total"] == d.price
    assert api.post("/api/orders", headers=headers(u), json={"confirmation_id": "cnf_fake"}).status_code == 403
    ok = api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"]})
    assert ok.status_code == 200 and ok.json()["status"] == "PLACED"
    again = api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"]})
    assert again.status_code == 409 and again.json()["detail"]["error"] == "CONFIRMATION_USED"


def test_cart_change_invalidates_confirmation(api):
    u = make_user(api)
    d = first_dish("R001")
    prev = _cart_and_preview(api, u, d).json()
    api.patch(f"/api/cart/items/{d.id}", headers=headers(u), json={"quantity": 3})
    r = api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"]})
    assert r.status_code == 409 and r.json()["detail"]["error"] == "CART_CHANGED"


def test_expired_confirmation(api):
    u = make_user(api)
    prev = _cart_and_preview(api, u, first_dish("R001")).json()
    with SessionLocal() as db:
        db.execute(update(Confirmation).where(Confirmation.id == prev["confirmation_id"])
                   .values(expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()
    r = api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"]})
    assert r.status_code == 410 and r.json()["detail"]["error"] == "CONFIRMATION_EXPIRED"


def test_stated_budget_is_hard_limit(api):
    u = make_user(api)
    d = first_dish("R001")
    r = _cart_and_preview(api, u, d, qty=2, max_total=d.price * 2 - 1)
    assert r.status_code == 422 and r.json()["detail"]["error"] == "OVER_STATED_BUDGET"


def test_profile_budget_is_soft_warning(api):
    u = make_user(api, budget=100)
    prev = _cart_and_preview(api, u, first_dish("R001")).json()
    assert any("usual budget" in w for w in prev["warnings"])
    assert api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"]}).status_code == 200


def test_above_2000_needs_second_confirmation(api):
    u = make_user(api, budget=400)
    d = first_dish("R001")
    qty = 2000 // d.price + 1
    prev = _cart_and_preview(api, u, d, qty=qty).json()
    assert prev["high_value"] is True and prev["total"] > 2000
    r = api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"]})
    assert r.status_code == 428 and r.json()["detail"]["error"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    r = api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"],
                                                         "confirm_high_value": True})
    assert r.status_code == 200


def test_order_address_always_from_profile(api):
    u = make_user(api, city="Pune")
    d = first_dish("R023", lambda x: x.veg_type == "veg")  # an injected restaurant
    prev = _cart_and_preview(api, u, d).json()
    order = api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"]}).json()
    assert "Baker" not in order["delivering_to"] and "Pune" in order["delivering_to"]


# ------------------------------------------------------------------ lifecycle (M2)

def test_lifecycle_and_cancel_rules(api):
    u = make_user(api)
    prev = _cart_and_preview(api, u, first_dish("R001")).json()
    order = api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"]}).json()
    # Move the clock: pretend it was placed long ago.
    with SessionLocal() as db:
        db.execute(update(Order).where(Order.id == order["order_id"]).values(placed_at=utcnow() - timedelta(hours=2)))
        db.commit()
    t = api.get(f"/api/orders/{order['order_id']}", headers=headers(u)).json()
    assert t["status"] == "DELIVERED"
    assert [h["status"] for h in t["status_history"]] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY",
                                                         "DELIVERED"]
    assert api.post(f"/api/orders/{order['order_id']}/cancel", headers=headers(u)).status_code == 409

    prev = _cart_and_preview(api, u, first_dish("R001")).json()
    o2 = api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"]}).json()
    c = api.post(f"/api/orders/{o2['order_id']}/cancel", headers=headers(u)).json()
    assert c["status"] == "CANCELLED"


def test_usual_order_memory(api):
    u = make_user(api)
    d = first_dish("R001")
    for _ in range(2):
        prev = _cart_and_preview(api, u, d).json()
        api.post("/api/orders", headers=headers(u), json={"confirmation_id": prev["confirmation_id"]})
    usual = api.get("/api/orders", headers=headers(u)).json()["usual"]
    assert usual["restaurant_id"] == "R001" and usual["kind"] == "usual" and usual["dishes"][0]["dish_id"] == d.id


# ------------------------------------------------------------------ group orders (bonus)

def test_group_order_flow(api):
    owner = make_user(api, diet="nonveg", city="Bengaluru")
    g = api.post("/api/groups", headers=headers(owner), json={"restaurant_id": "R001"}).json()
    assert g["link"].endswith(f"/group/{g['code']}")
    veg_dish = first_dish("R001", lambda d: d.veg_type == "veg" and "peanut" not in d.allergens)
    peanut_dish = next((d for d in cat.dishes_by_restaurant["R001"] if "peanut" in d.allergens), None)
    r = api.post(f"/api/groups/{g['code']}/items", json={"name": "Ravi", "dish_id": veg_dish.id, "quantity": 2,
                                                         "diet": "veg", "allergens": ["peanut"]})
    assert r.status_code == 200 and r.json()["members"] == ["Ravi"]
    if peanut_dish:  # friend's own allergen is enforced for the friend's items
        r = api.post(f"/api/groups/{g['code']}/items", json={"name": "Ravi", "dish_id": peanut_dish.id,
                                                             "allergens": ["peanut"]})
        assert r.status_code == 422
    other = make_user(api)
    assert api.post(f"/api/groups/{g['code']}/checkout", headers=headers(other)).status_code == 403
    cart = api.post(f"/api/groups/{g['code']}/checkout", headers=headers(owner)).json()
    assert cart["items"][0]["added_by"] == "Ravi" and cart["items"][0]["quantity"] == 2
    prev = api.post("/api/orders/preview", headers=headers(owner), json={}).json()
    assert api.post("/api/orders", headers=headers(owner), json={"confirmation_id": prev["confirmation_id"]}).status_code == 200


def test_openapi_lists_core_routes(api):
    paths = api.get("/openapi.json").json()["paths"]
    for p in ["/api/eval/token", "/api/restaurants", "/api/cart/items", "/api/orders/preview", "/api/orders",
              "/api/chat", "/api/voice/stt", "/api/groups"]:
        assert p in paths, p


def test_guest_then_profile_then_claim_keeps_everything(api):
    """D43: no email needed to start; the guest fills the profile, orders, and can later save the account."""
    g = api.post("/api/auth/guest").json()
    assert g["user"]["is_guest"] is True and g["user"]["onboarded"] is False and g["token"]
    h = {"Authorization": f"Bearer {g['token']}"}
    r = api.put("/api/me/profile", headers=h, json={"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"],
                                                    "default_budget": 400})
    assert r.status_code == 200 and r.json()["onboarded"] is True
    assert api.post("/api/cart/items", headers=h, json={"dish_id": "D0001"}).status_code == 200
    # Two guests are separate users.
    other = api.post("/api/auth/guest").json()
    assert other["user"]["user_id"] != g["user"]["user_id"]
    # Save the account: same user, same token, cart kept, and the email/password now log in.
    c = api.post("/api/auth/claim", headers=h, json={"email": "guest.saver@example.com", "password": "pass12345"})
    assert c.status_code == 200 and c.json()["user"]["is_guest"] is False
    assert c.json()["user"]["user_id"] == g["user"]["user_id"]
    assert api.get("/api/cart", headers=h).json()["items"]
    login = api.post("/api/auth/login", json={"email": "guest.saver@example.com", "password": "pass12345"})
    assert login.status_code == 200 and login.json()["user"]["user_id"] == g["user"]["user_id"]
    # A saved account can't be claimed again.
    assert api.post("/api/auth/claim", headers=h, json={"email": "x2@example.com", "password": "pass12345"}).status_code == 409


def test_nothing_under_budget_shows_closest_with_prices(api):
    """D45: if nothing fits the price, say so and show similar items with their prices, cheapest first."""
    u = make_user(api, diet="eggetarian", allergens=["peanut", "soy"], city="Hyderabad")
    res = api.get("/api/restaurants", headers=headers(u), params={"q": "egg biryani", "max_price": 150}).json()
    assert res["match"] == "over_budget" and res["results"]
    assert "Nothing for 'egg biryani' fits the user's budget of Rs 150" in res["note"]
    firsts = [r["matching_dishes"][0]["price"] for r in res["results"] if r["matching_dishes"]]  # closed ones have none
    assert firsts == sorted(firsts) and firsts[0] > 150
    # Within budget, nothing changes.
    ok = api.get("/api/restaurants", headers=headers(u), params={"q": "egg biryani", "max_price": 400}).json()
    assert ok["match"] == "exact"
