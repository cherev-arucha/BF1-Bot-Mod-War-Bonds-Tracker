"""War Bonds App: earn War Bonds from rank-ups, buy items, deliver them to the running game.

Modules:
    bank      - War Bond balance: earned from overall rank-ups in BF1Offline.db, minus purchases.
    shop      - Item list with prices and class-rank gates; records purchases in data/purchases.json.
    delivery  - Watches the mod's runtime log for new player bindings and switches purchased
                flags on (client player list + two server copies). See docs/findings.md.
"""
