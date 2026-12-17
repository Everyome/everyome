"""Everyome's own house styles: pink and green on clean grounds, set in IBM Plex.

Creation (theme id "entacmaea", kept so saved choices still work) is the default. Its colours are hand-set
rather than derived from the bubble-tip anemone, and its dark mode is "Night". Paper, Clinical, Bloom and
Moss are the same pair on other grounds. Token names follow themes.py; text colours (primary, accent, muted)
are chosen to pass WCAG AA on their surfaces, the bright pink and green (rulecol, data) are for marks and fills.
"""

PINK, GREEN = "#E8768E", "#6FA64C"
DATA = [PINK, GREEN, "#F2A35E", "#7FA6D9", "#B0566A", "#4A7A30", "#C9A97A", "#9A8AC0"]
SRC = [(PINK, "pink"), (GREEN, "green"), ("#F2A35E", "clownfish orange"), ("#C9A97A", "oral disc"), ("#FFFFFF", "ground"), ("#1E1418", "ink")]

# Night: Creation's dark mode, shared by Clinical
NIGHT = {"bg": "#141113", "surface": "#1B1719", "surface2": "#241E21", "ink": "#F4EFEC", "body": "#DCD4D1", "muted": "#9A9295", "rule": "#2E282B",
         "primary": "#F293A8", "rulecol": "#EF8AA0", "accent": "#93CC73", "highlight": "#F2A35E", "topbar": "#0B090A", "topbar_ink": "#F4EFEC",
         "topbar_accent": "#EF8AA0"}


def _h(id_, name, common, story, light, dark, data=DATA, src=SRC):
    return {"id": id_, "name": name, "species": "House style", "common": common, "story": story,
            "fonts": {"display": "IBM Plex Sans", "body": "IBM Plex Sans", "label": "IBM Plex Mono", "mono": "IBM Plex Mono"},
            "source": src, "light": light, "dark": dark, "data": data, "group": "House style", "style": "classic"}


HOUSE_STYLES = [
    _h("entacmaea", "House Style 1: Creation", "pink and green on white",
       "Everyome's own look: the bubble-tip anemone's rose tips and green bases on a clean white page.",
       {"bg": "#FFFFFF", "surface": "#FFFFFF", "surface2": "#F6F2F3", "ink": "#1E1418", "body": "#2E2327", "muted": "#746A6E", "rule": "#ECE7E8",
        "primary": "#B0566A", "rulecol": PINK, "accent": "#4A7A30", "highlight": "#F2A35E", "topbar": "#1E1418", "topbar_ink": "#FBF6F2",
        "topbar_accent": PINK},
       NIGHT),
    _h("paper", "Paper", "pink and green on warm paper",
       "Deeper rose and moss on an off-white page, like a printed journal.",
       {"bg": "#F7F4EE", "surface": "#FBF9F5", "surface2": "#EFEAE1", "ink": "#1D1B19", "body": "#2C2925", "muted": "#6F6962", "rule": "#DDD6CB",
        "primary": "#9E4558", "rulecol": "#D9677F", "accent": "#48702D", "highlight": "#C98A4E", "topbar": "#1D1B19", "topbar_ink": "#F7F4EE",
        "topbar_accent": "#D9677F"},
       {"bg": "#1A1816", "surface": "#221F1C", "surface2": "#2B2724", "ink": "#F2EEE7", "body": "#DDD7CE", "muted": "#A39B90", "rule": "#37322D",
        "primary": "#EE95A6", "rulecol": "#E07D93", "accent": "#9CC77F", "highlight": "#E0A86E", "topbar": "#100F0D", "topbar_ink": "#F2EEE7",
        "topbar_accent": "#E07D93"},
       data=["#D9677F", "#5E8C3E", "#C98A4E", "#6F8FB8", "#9E4558", "#48702D", "#B9A27E", "#8A7DAE"],
       src=[("#D9677F", "rose"), ("#5E8C3E", "moss"), ("#C98A4E", "ochre"), ("#B9A27E", "paper fibre"), ("#F7F4EE", "paper"), ("#1D1B19", "ink")]),
    _h("clinical", "Clinical", "greys, with pink and green as marks",
       "Almost colourless: pink and green appear only where something needs your eye.",
       {"bg": "#FFFFFF", "surface": "#FFFFFF", "surface2": "#F5F5F4", "ink": "#111111", "body": "#222222", "muted": "#6E6E6E", "rule": "#E6E6E6",
        "primary": "#B0566A", "rulecol": PINK, "accent": "#4A7A30", "highlight": "#8C8C8C", "topbar": "#111111", "topbar_ink": "#F5F5F4",
        "topbar_accent": PINK},
       {"bg": "#111111", "surface": "#181818", "surface2": "#202020", "ink": "#F2F2F2", "body": "#D8D8D8", "muted": "#9A9A9A", "rule": "#2C2C2C",
        "primary": "#F293A8", "rulecol": "#EF8AA0", "accent": "#93CC73", "highlight": "#9A9A9A", "topbar": "#000000", "topbar_ink": "#F2F2F2",
        "topbar_accent": "#EF8AA0"},
       data=[PINK, GREEN, "#5C5C5C", "#9A9A9A", "#B0566A", "#4A7A30", "#C4C4C4", "#2B2B2B"],
       src=[(PINK, "pink"), (GREEN, "green"), ("#5C5C5C", "grey"), ("#C4C4C4", "light grey"), ("#FFFFFF", "white"), ("#111111", "black")]),
    _h("bloom", "Bloom", "green on a blush-pink ground",
       "The warmest house style: a pale pink page with rose and leaf green.",
       {"bg": "#FCF1F2", "surface": "#FFFAFA", "surface2": "#F7E4E8", "ink": "#332026", "body": "#3E2A30", "muted": "#6F5F66", "rule": "#EBD9DC",
        "primary": "#A94F63", "rulecol": PINK, "accent": "#47702F", "highlight": "#F2A35E", "topbar": "#332026", "topbar_ink": "#FCF1F2",
        "topbar_accent": PINK},
       {"bg": "#22171B", "surface": "#2B1E23", "surface2": "#35252B", "ink": "#FBF0F2", "body": "#EBDCE0", "muted": "#B49FA6", "rule": "#43313A",
        "primary": "#F59AAE", "rulecol": "#EF8AA0", "accent": "#9CCB7E", "highlight": "#F2B07A", "topbar": "#150E11", "topbar_ink": "#FBF0F2",
        "topbar_accent": "#EF8AA0"},
       src=[(PINK, "pink"), (GREEN, "green"), ("#F2A35E", "clownfish orange"), ("#F7E4E8", "blush"), ("#FCF1F2", "ground"), ("#332026", "ink")]),
    _h("moss", "Moss", "pink on a pale green ground, green leading",
       "Green leads and pink accents, on a pale moss page.",
       {"bg": "#F3F5EE", "surface": "#FAFBF7", "surface2": "#E9EDE2", "ink": "#1B231A", "body": "#273125", "muted": "#626B5C", "rule": "#DCE3D4",
        "primary": "#3F6B2E", "rulecol": GREEN, "accent": "#A94F63", "highlight": "#C9A97A", "topbar": "#1B231A", "topbar_ink": "#F3F5EE",
        "topbar_accent": "#8BC66A"},
       {"bg": "#121711", "surface": "#192018", "surface2": "#212A1F", "ink": "#EEF3EA", "body": "#D6DFD0", "muted": "#98A492", "rule": "#2B3528",
        "primary": "#93CC73", "rulecol": "#7FBF5A", "accent": "#F293A8", "highlight": "#D9B98A", "topbar": "#0A0D09", "topbar_ink": "#EEF3EA",
        "topbar_accent": "#93CC73"},
       data=[GREEN, PINK, "#C9A97A", "#7FA6D9", "#4A7A30", "#B0566A", "#F2A35E", "#9A8AC0"],
       src=[(GREEN, "green"), (PINK, "pink"), ("#C9A97A", "bark"), ("#DCE3D4", "lichen"), ("#F3F5EE", "ground"), ("#1B231A", "ink")]),
]
