"""The planner models offered in the app. Any other model works too, through "Another server"."""

# id, name, note in English, note in Portuguese, lowest effort it accepts,
# dollars per million tokens (new input, cached input, output) at standard speed, December 2026.
PLANNERS = [
    ("gpt-6-luna", "GPT-6 Luna", "cheapest", "mais barato", "none", (0.10, 0.01, 0.50)),
    ("gpt-6.1-terra", "GPT-6.1 Terra", "10× the price", "10× o preço", "none", (1.00, 0.05, 5.00)),
    ("gpt-6.2-sol", "GPT-6.2 Sol", "20× the price", "20× o preço", "low", (2.00, 0.10, 10.00)),
    ("gpt-6.3-astra", "GPT-6.3 Astra", "80× the price", "80× o preço", "low", (8.00, 0.40, 40.00)),
]
PRICES = {p[0]: p[5] for p in PLANNERS}
EFFORT = {p[0]: p[4] for p in PLANNERS}
