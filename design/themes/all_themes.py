"""Every Everyome theme, ordered by group."""
from themes import THEMES
from species import SPECIES, G_ANEM, G_CORAL, G_ZOA, G_OCTO, G_BLACK, G_HYD, G_SCY, G_BOX, G_PARA
from derive import build
from house import HOUSE_STYLES

GROUPS = ["House style", G_ANEM, G_ZOA, G_CORAL, G_OCTO, G_BLACK, G_HYD, G_SCY, G_BOX, G_PARA]
HAND = {"gothic": "House style", "hydractinia": G_HYD, "acropora": G_CORAL, "aurelia": G_SCY, "physalia": G_HYD,
        "actinia": G_ANEM, "tubastraea": G_CORAL, "nematostella": G_ANEM, "zoanthus": G_ZOA, "kuroshio": G_ZOA,
        "parazoanthus": G_ZOA, "palythoa": G_ZOA, "corynactis": G_ZOA, "ricordea": G_ZOA,
        "anthopleura": G_ANEM}
VIVID_IDS = {"zoanthus", "kuroshio", "parazoanthus", "palythoa", "corynactis", "ricordea", "anthopleura"}

HOUSE_IDS = {h["id"] for h in HOUSE_STYLES}
ALL = ([{**t, "group": HAND[t["id"]], "style": "vivid" if t["id"] in VIVID_IDS else "classic"} for t in THEMES]
       + [build(s) for s in SPECIES if s["id"] not in HOUSE_IDS] + HOUSE_STYLES)
# Intent: house styles keep their theme ids (so saved choices still work) but carry Everyome's own names.
# Creation (id entacmaea, hand-set in house.py) is the default for new users; Paper, Clinical, Bloom and Moss are
# the same pink and green on other grounds; Creator is Gothic Cream, the SPLiTscape house style.
HOUSE = {"entacmaea": "House Style 1: Creation", "paper": "Paper", "clinical": "Clinical", "bloom": "Bloom", "moss": "Moss",
         "gothic": "House Style 2: Creator"}
for t in ALL:
    if t["id"] in HOUSE:
        t.update(name=HOUSE[t["id"]], group="House style")
ALL.sort(key=lambda t: (GROUPS.index(t["group"]), list(HOUSE).index(t["id"]) if t["id"] in HOUSE else 0, t["name"]))
