"""REST API: auth + profile (M1), the commerce endpoints (M2), the eval token contract,
live order tracking over SSE (G3) and group orders (bonus).
"""

from __future__ import annotations

import asyncio
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import commerce, groups, suggestions
from .auth import (
    client_ip, current_user, eval_token_limiter, hash_password, issue_token, login_limiter, revoke_token,
    verify_password,
)
from .catalogue import get_catalogue
from .config import settings
from .db import GUEST_EMAIL_DOMAIN, SessionLocal, User, get_db
from .errors import CommerceError
from .safety import normalize_allergens, normalize_diet
from .schemas import CartOut, MenuResult, OrderList, OrderOut, PreviewOut, ProfileOut, SearchResult

router = APIRouter(prefix="/api")


def _bad(e: ValueError) -> HTTPException:
    return HTTPException(status_code=422, detail=str(e))


# ------------------------------------------------------------------ profile helpers

def apply_profile(user: User, *, diet=None, allergens=None, city=None, budget=None, address_label=None,
                  address_line=None) -> None:
    """Validate and store profile fields. Unknown diet/allergen/city values are refused, not guessed."""
    cat = get_catalogue()
    if diet is not None:
        user.diet = normalize_diet(diet)
    if allergens is not None:
        user.allergens = normalize_allergens(allergens)
    if city is not None:
        c = cat.city_named(city)
        if c is None:
            raise ValueError(f"Twiggy delivers in {', '.join(cat.cities)}; '{city}' is not one of them")
        user.city = c
    if budget is not None:
        if not 50 <= int(budget) <= 100000:
            raise ValueError("Budget must be between 50 and 100000 rupees")
        user.default_budget = int(budget)
    if city is not None or address_label is not None:
        place = cat.place(user.city, address_label)  # D5: unknown/missing label -> city midpoint
        user.address_label, user.lat, user.lng = place.label, place.lat, place.lng
    if address_line is not None:
        user.address_line = address_line.strip()[:200]


# ------------------------------------------------------------------ auth (M1)

class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default="", max_length=80)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    token: str
    user: ProfileOut


@router.post("/auth/signup", response_model=TokenOut, tags=["auth"])
def signup(body: SignupIn, request: Request, db: Session = Depends(get_db)):
    login_limiter.check(client_ip(request))
    email = body.email.lower()
    if email.endswith("@" + GUEST_EMAIL_DOMAIN) or db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(body.password), name=body.name.strip() or email.split("@")[0],
                default_budget=settings.default_budget)
    apply_profile(user, city="Bengaluru")  # placeholder until the first-order form (D2)
    db.add(user)
    db.commit()
    return TokenOut(token=issue_token(db, user), user=commerce.profile_out(user))


@router.post("/auth/login", response_model=TokenOut, tags=["auth"])
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    login_limiter.check(client_ip(request))
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return TokenOut(token=issue_token(db, user), user=commerce.profile_out(user))


@router.post("/auth/guest", response_model=TokenOut, tags=["auth"])
def guest(request: Request, db: Session = Depends(get_db)):
    """D43: start as a guest. No email or password: a unique id and a token, then the first-order profile form.
    Works in incognito. The guest can save the account later with /auth/claim and keeps carts and orders."""
    eval_token_limiter.check(client_ip(request))
    tag = secrets.token_hex(4)
    user = User(email=f"guest-{tag}@{GUEST_EMAIL_DOMAIN}", name=f"Guest {tag[:4].upper()}",
                default_budget=settings.default_budget)
    apply_profile(user, city="Bengaluru")  # placeholder until the first-order form (D2)
    db.add(user)
    db.commit()
    return TokenOut(token=issue_token(db, user), user=commerce.profile_out(user))


@router.post("/auth/claim", response_model=TokenOut, tags=["auth"])
def claim(body: SignupIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Turn the current guest into a normal account (email + password), keeping its profile, cart and orders."""
    login_limiter.check(client_ip(request))
    if not user.is_guest:
        raise HTTPException(409, "This account already has an email and password")
    email = body.email.lower()
    if email.endswith("@" + GUEST_EMAIL_DOMAIN) or db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    user.email, user.password_hash = email, hash_password(body.password)
    if body.name.strip():
        user.name = body.name.strip()
    db.commit()
    auth = request.headers.get("authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else issue_token(db, user)
    return TokenOut(token=token, user=commerce.profile_out(user))


@router.post("/auth/logout", tags=["auth"])
def logout(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        revoke_token(db, auth[7:].strip())
    return {"ok": True}


@router.get("/me", response_model=ProfileOut, tags=["profile"])
def me(user: User = Depends(current_user)):
    return commerce.profile_out(user)


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    diet: str | None = None
    allergens: list[str] | None = None
    default_budget: int | None = None
    city: str | None = None
    address_label: str | None = Field(default=None, description="A neighbourhood from /api/meta/places")
    address_line: str | None = Field(default=None, description="Flat / street, free text")


@router.put("/me/profile", response_model=ProfileOut, tags=["profile"])
def update_profile(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The first-order form (D2) and later edits."""
    try:
        apply_profile(user, diet=body.diet, allergens=body.allergens, city=body.city, budget=body.default_budget,
                      address_label=body.address_label, address_line=body.address_line)
    except ValueError as e:
        raise _bad(e) from e
    if body.name is not None:
        user.name = body.name.strip()
    user.onboarded = True
    db.commit()
    return commerce.profile_out(user)


@router.get("/meta/places", tags=["profile"])
def places():
    """Cities and their preset neighbourhoods for the address dropdown (D5). First entry = default."""
    cat = get_catalogue()
    return {c: [{"label": p.label, "lat": p.lat, "lng": p.lng} for p in cat.neighbourhoods[c]] for c in cat.cities}


@router.get("/meta/options", tags=["profile"])
def options():
    from .safety import ALLERGENS, DIETS
    return {"diets": list(DIETS), "allergens": list(ALLERGENS), "cities": get_catalogue().cities,
            "high_value_threshold": settings.high_value_threshold}


# ------------------------------------------------------------------ eval token contract

class EvalProfileIn(BaseModel):
    diet: str = "nonveg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int | None = None
    address_label: str | None = Field(default=None, description="Optional preset neighbourhood (extension)")


@router.post("/eval/token", tags=["eval"])
def eval_token(body: EvalProfileIn, request: Request, db: Session = Depends(get_db)):
    """Required contract: create a fresh user with this profile and return {"token": "..."}, usable as the MCP
    bearer token. The address is the city midpoint (D5) unless a preset neighbourhood is named."""
    eval_token_limiter.check(client_ip(request))
    user = User(email=f"eval-{secrets.token_hex(6)}@eval.twiggy.local", name="Eval user", is_eval=True,
                onboarded=True)
    try:
        apply_profile(user, diet=body.diet, allergens=body.allergens, city=body.city,
                      budget=body.budget if body.budget is not None else settings.default_budget,
                      address_label=body.address_label)
    except ValueError as e:
        raise _bad(e) from e
    db.add(user)
    db.commit()
    return {"token": issue_token(db, user, kind="eval")}


# ------------------------------------------------------------------ commerce (M2)

def _run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except CommerceError as e:
        raise HTTPException(e.status, e.to_dict()) from e


@router.get("/restaurants", response_model=SearchResult, tags=["commerce"])
def search(q: str | None = None, cuisine: str | None = None, max_price: int | None = None,
           min_rating: float | None = None, max_eta_minutes: int | None = None, min_spice: int | None = None,
           max_spice: int | None = None, sort: str = "relevance", limit: int = 8, kind: str | None = None,
           user: User = Depends(current_user)):
    return _run(commerce.search_restaurants, user, query=q, cuisine=cuisine, max_price=max_price,
                min_rating=min_rating, max_eta_minutes=max_eta_minutes, min_spice=min_spice, max_spice=max_spice,
                sort=sort, limit=limit, kind=kind)


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResult, tags=["commerce"])
def menu(restaurant_id: str, user: User = Depends(current_user)):
    return _run(commerce.get_menu, user, restaurant_id)


@router.get("/cart", response_model=CartOut, tags=["commerce"])
def cart(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return commerce.view_cart(db, user)


class AddIn(BaseModel):
    dish_id: str
    quantity: int = 1
    replace_cart: bool = False


@router.post("/cart/items", response_model=CartOut, tags=["commerce"])
def cart_add(body: AddIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(commerce.add_to_cart, db, user, body.dish_id, body.quantity, body.replace_cart)


class QtyIn(BaseModel):
    quantity: int


@router.patch("/cart/items/{dish_id}", response_model=CartOut, tags=["commerce"])
def cart_update(dish_id: str, body: QtyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(commerce.update_cart_item, db, user, dish_id, body.quantity)


@router.delete("/cart", response_model=CartOut, tags=["commerce"])
def cart_clear(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return commerce.clear_cart(db, user)


class PreviewIn(BaseModel):
    max_total: int | None = None


@router.post("/orders/preview", response_model=PreviewOut, tags=["commerce"])
def preview(body: PreviewIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(commerce.preview_order, db, user, body.max_total)


class PlaceIn(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


@router.post("/orders", response_model=OrderOut, tags=["commerce"])
def place(body: PlaceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(commerce.place_order, db, user, body.confirmation_id, body.confirm_high_value)


@router.get("/orders", response_model=OrderList, tags=["commerce"])
def orders(limit: int = 10, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return commerce.list_orders(db, user, limit)


@router.get("/orders/{order_id}", response_model=OrderOut, tags=["commerce"])
def order(order_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(commerce.track_order, db, user, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut, tags=["commerce"])
def cancel(order_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(commerce.cancel_order, db, user, order_id)


@router.get("/orders/{order_id}/stream", tags=["commerce"])
async def order_stream(order_id: str, user: User = Depends(current_user)):
    """G3: Server-Sent Events. Pushes the order every time its status changes, until delivered/cancelled."""
    user_id = user.id

    async def events():
        last = None
        for _ in range(60 * 30):  # at most ~30 minutes of streaming
            with SessionLocal() as db:
                u = db.get(User, user_id)
                try:
                    out = commerce.track_order(db, u, order_id)
                except CommerceError as e:
                    yield f"event: error\ndata: {e.to_json()}\n\n"
                    return
            if out.status != last:
                last = out.status
                yield f"event: status\ndata: {out.model_dump_json()}\n\n"
            if out.status in ("DELIVERED", "CANCELLED"):
                return
            yield ": keep-alive\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/suggestions", tags=["commerce"])
def suggest(user: User = Depends(current_user)):
    return suggestions.get_suggestions(user)


# ------------------------------------------------------------------ group orders (bonus)

class GroupIn(BaseModel):
    restaurant_id: str


@router.post("/groups", tags=["groups"])
def group_create(body: GroupIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(groups.create_group, db, user, body.restaurant_id)


@router.get("/groups/mine", tags=["groups"])
def group_mine(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return groups.my_groups(db, user)


@router.get("/groups/{code}", tags=["groups"])
def group_get(code: str, db: Session = Depends(get_db)):
    """Public: anyone with the link can see the shared cart and the restaurant's full menu."""
    g = _run(groups.get_group, db, code)
    out = groups.group_out(g)
    cat = get_catalogue()
    out["menu"] = [
        {"id": d.id, "name": d.name, "price": d.price, "veg_type": d.veg_type, "jain_friendly": d.jain_friendly,
         "spice_level": d.spice_level, "allergens": list(d.allergens)}
        for d in cat.dishes_by_restaurant[g.restaurant_id]
    ]
    return out


class GroupItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    dish_id: str
    quantity: int = 1
    diet: str | None = None
    allergens: list[str] = []


@router.post("/groups/{code}/items", tags=["groups"])
def group_add(code: str, body: GroupItemIn, request: Request, db: Session = Depends(get_db)):
    login_limiter.check(client_ip(request))
    return _run(groups.add_group_item, db, code, body.name, body.dish_id, body.quantity, body.diet, body.allergens)


@router.delete("/groups/{code}/items/{item_id}", tags=["groups"])
def group_remove(code: str, item_id: str, name: str, db: Session = Depends(get_db)):
    return _run(groups.remove_group_item, db, code, item_id, name)


@router.post("/groups/{code}/checkout", response_model=CartOut, tags=["groups"])
def group_checkout(code: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(groups.checkout_group, db, user, code)

