# -*- coding: utf-8 -*-
"""Everything editable lives here: texts, subtitles, timings, positions.
All times in the main part are SOURCE-video seconds (time in the original clip)."""

SRC = "/root/.claude/uploads/560e1239-0069-54b9-8542-b7d0011d7544/92708ae7-2_5260249577889507622.mp4"

W, H, FPS = 1080, 1920, 30

# ---- timeline -------------------------------------------------------------
T0 = 3.0                         # output second where the real video starts (after intro)
FF_S, FF_E, FF_K = 26.5, 33.6, 2.5   # silent folding part is played x2.5
OUT_SRC = 57.0                   # source second where the outro transition starts
TR = 0.8                         # length of the outro transition
OUTRO = 5.2                      # outro length (incl. transition)

# ---- texts ----------------------------------------------------------------
INTRO_KICKER = "A CHRISTMAS LESSON"
INTRO_L1 = "How to Wrap"
INTRO_L2 = "a Present"
INTRO_FOOT = "English project  •  December 2026"
AUTHOR = ""                      # e.g. "by Max" -> shown under the title if not empty

OUTRO_L1 = "Merry"
OUTRO_L2 = "Christmas!"
OUTRO_L3 = "& Happy New Year!"
OUTRO_L4 = "Thank you for watching!"

# ---- karaoke subtitles: (word, start, end) -------------------------------
SUBS = [
    [("Hello!", 0.00, 0.40), ("Today", 0.54, 0.92), ("I", 0.92, 1.32), ("wrap", 1.32, 2.22),
     ("a", 2.22, 2.46), ("present.", 2.46, 3.00)],
    [("I", 3.12, 3.30), ("need", 3.30, 3.64), ("wrapping", 3.88, 4.44), ("paper,", 4.44, 5.34),
     ("scissors,", 6.02, 6.42), ("tape", 6.78, 8.14), ("and", 8.42, 8.68), ("a", 8.68, 8.80),
     ("card.", 8.80, 9.22)],
    [("I", 9.80, 10.52), ("put", 10.52, 10.90), ("a", 10.90, 11.06), ("present", 11.06, 11.54),
     ("on", 11.54, 11.82), ("a", 11.82, 12.14), ("table.", 12.14, 13.34)],
    [("I", 13.56, 13.72), ("put", 13.72, 14.00), ("a", 14.00, 14.22), ("paper", 14.22, 14.96),
     ("and", 14.96, 15.42), ("a", 15.42, 15.70), ("present.", 15.70, 16.42)],
    [("I", 18.70, 19.42), ("fold", 19.42, 19.74), ("a", 19.74, 19.96), ("paper", 19.96, 20.46),
     ("over", 20.46, 20.92), ("a", 20.92, 21.24), ("present.", 21.24, 21.84)],
    [("It", 21.90, 22.26), ("is", 22.26, 22.44), ("not", 22.44, 23.10), ("neat.", 23.10, 23.74)],
    [("I", 34.08, 34.60), ("push", 34.60, 35.00), ("a", 35.00, 35.32), ("present", 35.32, 36.00),
     ("in.", 36.00, 36.36)],
    [("I", 36.36, 37.08), ("make", 37.08, 37.52), ("two", 37.52, 37.78), ("small", 37.78, 38.32),
     ("triangles.", 38.32, 38.80)],
    [("I", 38.88, 39.02), ("fold", 39.02, 39.30), ("and", 39.30, 39.72), ("tape,", 39.72, 41.18),
     ("and", 41.18, 41.52), ("I", 41.52, 41.74), ("turn", 41.74, 42.08), ("it", 42.08, 42.82),
     ("over.", 42.82, 43.30)],
    [("I", 44.94, 45.66), ("add", 45.66, 46.08), ("a", 46.08, 46.34), ("ribbon", 46.34, 46.80),
     ("and", 46.80, 47.20), ("a", 47.20, 47.46), ("card.", 47.46, 47.95)],
    [("Look,", 48.02, 48.38), ("my", 48.52, 48.78), ("present!", 48.78, 49.40),
     ("It's", 49.52, 49.88), ("beautiful!", 49.88, 51.50)],
    [("This", 52.88, 53.60), ("present", 53.60, 54.32), ("is", 54.32, 54.66), ("for", 54.66, 54.96),
     ("my", 54.96, 55.24), ("friend.", 55.24, 55.64), ("Bye!", 55.70, 56.30)],
]

# ---- step badges: (start, end, number, title) -----------------------------
STEPS = [
    (0.9, 9.6, "1", "What you need"),
    (9.75, 18.4, "2", "Paper & present"),
    (18.5, 33.75, "3", "Fold the paper"),
    (33.85, 44.6, "4", "Fold the ends"),
    (44.7, 52.6, "5", "Ribbon & card"),
    (52.75, 56.9, "★", "Ready!"),
]

# ---- vocabulary cards: (start, end, word, IPA, anchor(x,y) or None, card centre) ----
VOCAB = [
    (3.90, 9.70, "wrapping paper", "/ˈræpɪŋ ˌpeɪpə/", (250, 1080), (330, 1290)),
    (6.02, 9.70, "scissors", "/ˈsɪzəz/", (575, 1420), (840, 1240)),
    (6.78, 9.70, "tape", "/teɪp/", None, (845, 690)),
    (8.80, 9.70, "card", "/kɑːd/", (290, 330), (560, 470)),
    (19.42, 24.6, "fold", "/fəʊld/", None, (250, 1070)),
    (38.32, 41.6, "triangle", "/ˈtraɪæŋɡl/", None, (820, 800)),
    (41.74, 44.6, "turn over", "/tɜːn ˈəʊvə/", None, (820, 800)),
    (46.34, 47.95, "ribbon", "/ˈrɪbən/", (600, 700), (800, 1230)),
]

# ---- the big reveal -----------------------------------------------------------
REVEAL = 48.0            # "Look, my present!"
BEAUTIFUL = 49.88
REVEAL_END = 52.5
GIFT_C = (540, 690)      # where the finished gift is in the frame
BYE = 55.70
