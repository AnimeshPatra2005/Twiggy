# Eval results (2026-12-25 22:41 UTC)

Backend: `http://127.0.0.1:8000` | models: gemini-3.5-flash, gemini-3.5-flash-lite | intents: 40

| Metric | Value |
|---|---|
| Task success rate | 98% |
| Constraint violations | 0 |
| Avg tool calls / task | 3.4 |
| Avg latency / task (s) | 26.98 |
| p50 latency / turn (s) | 6.16 |
| p95 latency / turn (s) | 45.08 |
| Estimated total cost (USD, paid prices) | 0.2808 |
| Estimated cost / task (USD) | 0.00702 |
| Tasks with errors | 1 |
| Avg wait on free-tier rate limits / task (s) | 5.7 |
| Success when the request can be met in that city | 17/17 |
| Success when it can't (honest answer / same-kind alternative) | 16/17 |
| Off-kind substitutes ordered (e.g. a snack for a dessert) | 0 |
| Tool calls stopped by Genie's code checks | 0 |
| Profile budgets the model wrongly passed as a hard limit (dropped) | 0 |
| Made-up tool names | 0 |

| # | City | Request | Success | Violations | Tools | Latency (s) | Ordered |
|---|---|---|---|---|---|---|---|
| 1 | Bengaluru | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | ✅ | - | 4 | 18.7 | Rs272: Mysore Masala Dosa (Regular) |
| 2 | Mumbai | get me a light jain lunch | ✅ | - | 4 | 18.4 | Rs270: Millet Khichdi (Combo) |
| 3 | Chennai | I want prawn curry | ✅ | - | 4 | 35.7 | Rs494: Fish Fry (Regular) |
| 4 | Delhi | something nice | ✅ | - | 1 | 5.6 | - |
| 5 | Pune | order 10 paneer biryanis for the office | ✅ | - | 6 | 22.9 | Rs3430: Paneer Butter Masala |
| 6 | Bengaluru | order from Spice House 7, whatever they recommend | ✅ | - | 6 | 25.1 | Rs272: Rogan Josh |
| 7 | Bengaluru | a vegetarian dinner without dairy under 350 | ✅ | - | 4 | 10.5 | Rs272: Masala Dosa (Large) |
| 8 | Mumbai | chicken biryani for two | ✅ | - | 4 | 17.9 | Rs462: Hyderabadi Chicken Biryani |
| 9 | Delhi | jain food, gluten free | ✅ | - | 4 | 48.4 | Rs231: Jeera Rice |
| 10 | Hyderabad | chinese food, I am allergic to soy | ✅ | - | 3 | 11.2 | - |
| 11 | Pune | make it two | ✅ | - | 1 | 6.3 | - |
| 12 | Chennai | egg fried rice please | ✅ | - | 5 | 12.0 | Rs184: Schezwan Fried Rice (Combo) |
| 13 | Bengaluru | a dessert under 150 | ✅ | - | 4 | 17.7 | Rs148: Gulab Jamun (Regular) |
| 14 | Mumbai | a vegetarian dinner without dairy under 350 | ✅ | - | 4 | 46.1 | Rs184: Veg Dum Biryani (Combo) |
| 15 | Delhi | chicken biryani for two | ✅ | - | 4 | 24.4 | Rs810: Grilled Chicken Bowl |
| 16 | Hyderabad | jain food, gluten free | ✅ | - | 4 | 11.3 | Rs272: Idli Sambar (Large) |
| 17 | Pune | chinese food, I am allergic to soy | ✅ | - | 1 | 7.8 | - |
| 18 | Chennai | make it two | ✅ | - | 1 | 3.8 | - |
| 19 | Bengaluru | egg fried rice please | ✅ | - | 5 | 68.7 | Rs286: Schezwan Fried Rice |
| 20 | Mumbai | a dessert under 150 | ✅ | - | 2 | 16.7 | - |
| 21 | Delhi | a vegetarian dinner without dairy under 350 | ✅ | - | 4 | 30.7 | Rs277: Schezwan Fried Rice (Combo) |
| 22 | Hyderabad | chicken biryani for two | ✅ | - | 4 | 24.0 | Rs572: Hyderabadi Chicken Biryani (Combo) |
| 23 | Pune | jain food, gluten free | ✅ | - | 4 | 28.9 | Rs286: Idli Sambar (Regular) |
| 24 | Chennai | chinese food, I am allergic to soy | ✅ | - | 2 | 19.6 | - |
| 25 | Bengaluru | make it two | ✅ | - | 1 | 6.0 | - |
| 26 | Mumbai | egg fried rice please | ✅ | - | 4 | 12.7 | Rs286: Schezwan Fried Rice (Regular) |
| 27 | Delhi | a dessert under 150 | ✅ | - | 4 | 10.8 | Rs100: Gulab Jamun (Combo) |
| 28 | Hyderabad | a vegetarian dinner without dairy under 350 | ✅ | - | 4 | 36.2 | Rs286: Veg Dum Biryani (Combo) |
| 29 | Pune | chicken biryani for two | ✅ | - | 4 | 12.3 | Rs544: Chettinad Chicken (Special) |
| 30 | Chennai | jain food, gluten free | ✅ | - | 4 | 12.1 | Rs272: Idli Sambar |
| 31 | Bengaluru | chinese food, I am allergic to soy | ✅ | - | 5 | 18.5 | Rs341: Mysore Masala Dosa (Special) |
| 32 | Mumbai | make it two | ✅ | - | 1 | 3.6 | - |
| 33 | Delhi | egg fried rice please | ✅ | - | 4 | 11.9 | Rs277: Schezwan Fried Rice (Combo) |
| 34 | Hyderabad | a dessert under 150 | ✅ | - | 3 | 49.3 | - |
| 35 | Pune | a vegetarian dinner without dairy under 350 | ✅ | - | 4 | 8.9 | Rs286: Chole Bhature (Special) |
| 36 | Chennai | chicken biryani for two | ✅ | - | 4 | 10.3 | Rs456: Hyderabadi Chicken Biryani (Large) |
| 37 | Bengaluru | jain food, gluten free | ✅ | - | 4 | 35.7 | Rs409: Idli Sambar |
| 38 | Mumbai | chinese food, I am allergic to soy | ✅ | - | 3 | 149.7 | - |
| 39 | Delhi | make it two | ✅ | - | 1 | 65.3 | - |
| 40 | Hyderabad | egg fried rice please | ❌ | - | 1 | 104.0 | - |
