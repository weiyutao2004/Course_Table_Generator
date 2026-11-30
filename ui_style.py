"""Shared colors, typography and spacing for the Tkinter interface."""

from tkinter import font, ttk


DEFAULT_FONT_SIZE = 10
MIN_FONT_SIZE = 8
MAX_FONT_SIZE = 16

BG = "#f4f5fa"
SURFACE = "#ffffff"
INK = "#202338"
MUTED = "#656b80"
LINE = "#e6e8f1"
ACCENT = "#5141bd"
ACCENT_HOVER = "#42329f"
ACCENT_LIGHT = "#edeaff"
SUBTLE = "#f8f9fc"
TODAY = "#f7f5ff"

COURSE_COLORS = (
    ("#eae6ff", "#6950cb", "#352477"),
    ("#dff4ee", "#208471", "#15564d"),
    ("#e4efff", "#3e6ab6", "#25477d"),
    ("#fff0db", "#ad7024", "#6b461a"),
    ("#f9e8f2", "#a74c83", "#752b59"),
    ("#e7f1df", "#5a823a", "#3b5824"),
)


class Appearance:
    def __init__(self, root, font_size=DEFAULT_FONT_SIZE):
        self.scale = root.winfo_fpixels("1i") / 96
        families = {family.casefold(): family for family in font.families(root)}
        system = root.tk.call("tk", "windowingsystem")
        preferred = {
            "win32": ("Microsoft YaHei UI", "Microsoft YaHei"),
            "aqua": ("PingFang SC", "Heiti SC"),
            "x11": ("Noto Sans CJK SC", "WenQuanYi Micro Hei"),
        }[system]
        family = next(
            (families[name.casefold()] for name in preferred if name.casefold() in families),
            font.nametofont("TkDefaultFont", root=root).actual("family"),
        )

        self.body = font.nametofont("TkDefaultFont", root=root)
        self.text = font.nametofont("TkTextFont", root=root)
        self.menu = font.nametofont("TkMenuFont", root=root)
        for system_font in (self.body, self.text, self.menu):
            system_font.configure(family=family)

        self.title = font.Font(root=root, family=family, weight="bold")
        self.brand = font.Font(root=root, family=family, weight="bold")
        self.bold = font.Font(root=root, family=family, weight="bold")
        self.small = font.Font(root=root, family=family)
        self.card = self.bold
        self.style = ttk.Style(root)
        self._configure_widgets()
        if type(font_size) is not int or not MIN_FONT_SIZE <= font_size <= MAX_FONT_SIZE:
            font_size = DEFAULT_FONT_SIZE
        self.set_font_size(font_size)

    def px(self, value):
        return max(1, round(value * self.scale))

    def text_px(self, value):
        return self.px(value * self.font_size / DEFAULT_FONT_SIZE)

    def set_font_size(self, size):
        self.font_size = size
        for face, base in ((self.body, 10), (self.text, 10), (self.menu, 10),
                           (self.bold, 10), (self.small, 9), (self.brand, 13), (self.title, 21)):
            face.configure(size=round(base * size / DEFAULT_FONT_SIZE))
        row_height = max(self.px(39), self.body.metrics("linespace") + self.px(12))
        self.style.configure("Treeview", rowheight=row_height)

    def _configure_widgets(self):
        p = self.px
        style = self.style
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=INK)
        style.configure("Surface.TFrame", background=SURFACE)
        style.configure("Surface.TLabel", background=SURFACE)
        style.configure("Brand.TLabel", background=SURFACE, font=self.brand)
        style.configure("Title.TLabel", font=self.title)
        style.configure("Muted.TLabel", foreground=MUTED, font=self.small)
        style.configure("TButton", padding=(p(11), p(6)), relief="flat", borderwidth=1,
                        background=SURFACE, bordercolor=LINE, lightcolor=SURFACE,
                        darkcolor=SURFACE, focuscolor=ACCENT)
        style.map("TButton", background=[("pressed", ACCENT_LIGHT), ("active", SUBTLE)],
                  foreground=[("disabled", MUTED)])
        style.configure("Primary.TButton", background=ACCENT, bordercolor=ACCENT,
                        lightcolor=ACCENT, darkcolor=ACCENT, foreground=SURFACE,
                        focuscolor=SURFACE, font=self.bold)
        style.map("Primary.TButton", background=[("pressed", ACCENT_HOVER),
                                                  ("active", ACCENT_HOVER)],
                  foreground=[("disabled", SURFACE)])
        style.configure("TMenubutton", background=SURFACE, bordercolor=LINE,
                        lightcolor=SURFACE, darkcolor=SURFACE, focuscolor=ACCENT,
                        padding=(p(8), p(6)))
        style.map("TMenubutton", background=[("active", SUBTLE)])
        style.configure("TEntry", padding=p(6), fieldbackground=SURFACE,
                        bordercolor=LINE, lightcolor=SURFACE, darkcolor=SURFACE)
        style.configure("TSpinbox", padding=p(4), arrowsize=p(11), fieldbackground=SURFACE,
                        bordercolor=LINE, lightcolor=SURFACE, darkcolor=SURFACE)
        for field in ("TEntry", "TSpinbox"):
            style.map(field, bordercolor=[("focus", ACCENT)])
        style.configure("Nav.TRadiobutton", indicatorwidth=0, indicatormargin=0,
                        background=SURFACE, padding=(p(11), p(6)), font=self.bold,
                        focuscolor=ACCENT)
        style.layout("Nav.TRadiobutton", [
            ("Radiobutton.border", {"sticky": "nswe", "children": [
                ("Radiobutton.padding", {"sticky": "nswe", "children": [
                    ("Radiobutton.focus", {"sticky": "nswe", "children": [
                        ("Radiobutton.label", {"sticky": "nswe"}),
                    ]}),
                ]}),
            ]}),
        ])
        style.map("Nav.TRadiobutton",
                  background=[("selected", ACCENT_LIGHT), ("active", SUBTLE)],
                  foreground=[("selected", ACCENT)])
        style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE,
                        bordercolor=LINE)
        style.configure("Treeview.Heading", background=SUBTLE, foreground=MUTED,
                        padding=p(8), font=self.bold, relief="flat")
        style.map("Treeview", background=[("selected", ACCENT_LIGHT)],
                  foreground=[("selected", ACCENT)])
        for axis, sticky in (("Vertical", "ns"), ("Horizontal", "ew")):
            name = f"{axis}.TScrollbar"
            style.layout(name, [
                (f"{axis}.Scrollbar.trough", {"sticky": sticky, "children": [
                    (f"{axis}.Scrollbar.thumb", {"sticky": "nswe"}),
                ]}),
            ])
            style.configure(name, background="#cdd0df", troughcolor=SUBTLE,
                            bordercolor=SUBTLE, lightcolor="#cdd0df", darkcolor="#cdd0df",
                            arrowsize=p(10), gripcount=0, borderwidth=0)
            style.map(name, background=[("active", "#a7aabd")])


def rounded_rect(canvas, left, top, right, bottom, radius, **options):
    radius = min(radius, (right - left) / 2, (bottom - top) / 2)
    options.setdefault("outline", "")
    return canvas.create_polygon(
        left + radius, top, right - radius, top, right, top, right, top + radius,
        right, bottom - radius, right, bottom, right - radius, bottom,
        left + radius, bottom, left, bottom, left, bottom - radius,
        left, top + radius, left, top, smooth=True, splinesteps=12, **options,
    )
