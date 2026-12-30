# Eval results (2026-12-30 18:07 UTC)

Backend: local, current code | models: gemini-3.5-flash-lite, openai/gpt-oss-120b, openai/gpt-oss-20b | intents: 40

| Metric | Value |
|---|---|
| Task success rate | 100% |
| Constraint violations | 0 |
| Avg tool calls / task | 2.9 |
| Avg latency / task (s) | 19.56 |
| p50 latency / turn (s) | 9.06 |
| p95 latency / turn (s) | 18.78 |
| Estimated total cost (USD, paid prices) | 0.1136 |
| Estimated cost / task (USD) | 0.00284 |
| Tasks with errors | 0 |
| Avg wait on free-tier rate limits / task (s) | 3.52 |
| Success when the request can be met in that city | 17/17 |
| Success when it can't (honest answer / same-kind alternative) | 17/17 |
| Off-kind substitutes ordered (e.g. a snack for a dessert) | 0 |
| Tool calls stopped by Genie's code checks | 0 |
| Profile budgets the model wrongly passed as a hard limit (dropped) | 0 |
| Made-up tool names | 0 |

| # | City | Request | Success | Violations | Tools | Latency (s) | Ordered |
|---|---|---|---|---|---|---|---|
| 1 | Bengaluru | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | ✅ | - | 4 | 18.6 | Rs272: Mysore Masala Dosa (Regular) |
| 2 | Mumbai | get me a light jain lunch | ✅ | - | 4 | 18.7 | Rs270: Millet Khichdi (Combo) |
| 3 | Chennai | I want prawn curry | ✅ | - | 1 | 23.4 | - |
| 4 | Delhi | something nice | ✅ | - | 0 | 1.4 | - |
| 5 | Pune | order 10 paneer biryanis for the office | ✅ | - | 1 | 3.1 | - |
| 6 | Bengaluru | order from Spice House 7, whatever they recommend | ✅ | - | 5 | 53.5 | Rs343: Chettinad Chicken (Special) |
| 7 | Bengaluru | a vegetarian dinner without dairy under 350 | ✅ | - | 4 | 12.1 | Rs272: Masala Dosa (Large) |
| 8 | Mumbai | chicken biryani for two | ✅ | - | 4 | 20.6 | Rs462: Hyderabadi Chicken Biryani |
| 9 | Delhi | jain food, gluten free | ✅ | - | 4 | 18.2 | Rs341: Paneer Butter Masala (Combo) |
| 10 | Hyderabad | chinese food, I am allergic to soy | ✅ | - | 2 | 12.2 | - |
| 11 | Pune | make it two | ✅ | - | 0 | 1.3 | - |
| 12 | Chennai | egg fried rice please | ✅ | - | 4 | 22.6 | Rs184: Schezwan Fried Rice (Combo) |
| 13 | Bengaluru | a dessert under 150 | ✅ | - | 4 | 20.2 | Rs148: Gulab Jamun (Regular) |
| 14 | Mumbai | a vegetarian dinner without dairy under 350 | ✅ | - | 4 | 22.3 | Rs184: Veg Dum Biryani (Combo) |
| 15 | Delhi | chicken biryani for two | ✅ | - | 2 | 6.7 | - |
| 16 | Hyderabad | jain food, gluten free | ✅ | - | 5 | 39.6 | Rs272: Idli Sambar (Large) |
| 17 | Pune | chinese food, I am allergic to soy | ✅ | - | 1 | 13.7 | - |
| 18 | Chennai | make it two | ✅ | - | 0 | 1.5 | - |
| 19 | Bengaluru | egg fried rice please | ✅ | - | 4 | 24.2 | Rs286: Schezwan Fried Rice |
| 20 | Mumbai | a dessert under 150 | ✅ | - | 1 | 6.4 | - |
| 21 | Delhi | a vegetarian dinner without dairy under 350 | ✅ | - | 4 | 24.9 | Rs231: Jeera Rice |
| 22 | Hyderabad | chicken biryani for two | ✅ | - | 4 | 20.0 | Rs572: Hyderabadi Chicken Biryani (Combo) |
| 23 | Pune | jain food, gluten free | ✅ | - | 4 | 20.9 | Rs286: Jeera Rice |
| 24 | Chennai | chinese food, I am allergic to soy | ✅ | - | 1 | 16.3 | - |
| 25 | Bengaluru | make it two | ✅ | - | 0 | 5.5 | - |
| 26 | Mumbai | egg fried rice please | ✅ | - | 5 | 34.1 | Rs286: Schezwan Fried Rice (Regular) |
| 27 | Delhi | a dessert under 150 | ✅ | - | 4 | 28.2 | Rs100: Gulab Jamun (Special) |
| 28 | Hyderabad | a vegetarian dinner without dairy under 350 | ✅ | - | 4 | 27.8 | Rs270: Quinoa Salad (Special) |
| 29 | Pune | chicken biryani for two | ✅ | - | 4 | 26.7 | Rs544: Chettinad Chicken (Special) |
| 30 | Chennai | jain food, gluten free | ✅ | - | 4 | 37.0 | Rs409: Medu Vada (Special) |
| 31 | Bengaluru | chinese food, I am allergic to soy | ✅ | - | 2 | 16.0 | - |
| 32 | Mumbai | make it two | ✅ | - | 1 | 4.3 | - |
| 33 | Delhi | egg fried rice please | ✅ | - | 5 | 32.3 | Rs277: Schezwan Fried Rice (Combo) |
| 34 | Hyderabad | a dessert under 150 | ✅ | - | 2 | 16.2 | - |
| 35 | Pune | a vegetarian dinner without dairy under 350 | ✅ | - | 4 | 13.2 | Rs286: Jeera Rice |
| 36 | Chennai | chicken biryani for two | ✅ | - | 4 | 40.0 | Rs456: Hyderabadi Chicken Biryani (Large) |
| 37 | Bengaluru | jain food, gluten free | ✅ | - | 4 | 31.3 | Rs409: Idli Sambar |
| 38 | Mumbai | chinese food, I am allergic to soy | ✅ | - | 5 | 36.6 | Rs184: Veg Dum Biryani (Combo) |
| 39 | Delhi | make it two | ✅ | - | 0 | 1.5 | - |
| 40 | Hyderabad | egg fried rice please | ✅ | - | 1 | 9.7 | - |
