"""Faceplate: the visible front of the doorbell, mounted on the mock door panel.

    python faceplate.py      # writes faceplate.stl, faceplate.png, faceplate_drawing.png

There is no cooler (Pablo, 2026-12-01) and the Pi throttled at 85 C in open air
under full load, so nothing encloses the Pi. The plate sits on the front of the
panel; the Pi hangs behind it on three standoffs, through a cutout in the panel,
in open air, with its USB plugs behind the panel too. Front (y = 0) faces the visitor; x runs right, z up.

Layout: Mini PiTFT window upper left (the Pi's GPIO edge is at the top), status
light and fallback button (Qwiic Button) in a right-hand column, speaker grille
lower left. The status light is the NeoPixel on the Adafruit 4991 I2C encoder
board, which sits beside the encoder behind the plate: the plate is thinned to a
0.6 mm halo around the knob so the light glows through. The Pi's USB-A/Ethernet side faces
right, so the USB plugs stay hidden behind the plate.

Known sizes: Pi 5 board and holes (Raspberry Pi drawing); Mini PiTFT board
38.6 x 24.5 mm on header pins 1-24. Not measured: where the PiTFT's screen sits
on the Pi, the PiTFT stack height, the encoder bushing and the button cap. So the
window and holes are oversized, the standoffs leave room for a taller stack, and
the encoder board mounts by its encoder nut; the Qwiic Button board is hot-glued
behind its hole with the cap poking through. Print face down in light-coloured
PLA so the halo glows.
"""
import os

import numpy as np

from cadkit import box, cyl_y, rounded_box, to_trimesh, render

HERE = os.path.dirname(os.path.abspath(__file__))

# --- parameters (mm) -------------------------------------------------------------------
W, H, T = 160.0, 120.0, 3.0         # plate width, height, thickness
CORNER = 10.0
RIM, RIM_WALL = 6.0, 2.5            # lip around the back: makes it read as a device, stiffens it
PI_W, PI_H, PCB = 85.0, 56.0, 1.6
PI_X, PI_TOP = 16.0, 106.0          # Pi's left edge and its top (GPIO) edge, in plate coordinates
PANEL = 6.0                         # mock door panel thickness (foam board ~5, cardboard 4-7)
PORTS = 16.0                        # USB/Ethernet stack height on the Pi
STACK = RIM + PANEL + PORTS + 3.0   # plate back to the Pi's component face: the Pi and its USB plugs sit
                                    # wholly behind the panel; the screen (PiTFT stack ~13-15) looks out
                                    # through the window and the panel cutout, ~15 mm behind the plate
PI_HOLES = [(61.5, 3.5), (3.5, 52.5), (61.5, 52.5)]   # (x from left, down from GPIO edge); the 4th is under the PiTFT
SCREEN_C = (22.0, 12.0)             # screen centre from the Pi's left / GPIO edge (estimate: PiTFT on pins 1-24)
WIN_W, WIN_H = 50.0, 34.0           # visible area ~25 x 14 sits ~17 mm behind the plate: this window keeps it
                                    # readable ~35 degrees off-axis (a visitor looks down at it) and covers the estimate
LIGHT_C = (132.0, 88.0)             # status light: encoder shaft hole
LIGHT_D = 7.5                       # encoder bushing goes through and its nut holds the board;
                                    # widen with a drill or knife if the bushing is bigger
HALO_D, HALO_SKIN = 30.0, 0.6       # plate thinned to 0.6 mm around the knob for the NeoPixel to glow through
BUTTON_C = (132.0, 48.0)            # fallback button
BUTTON_D = 15.0
GRILLE = (16.0, 12.0, 76.0, 30.0)   # speaker grille: x, z, width, height
MOUNT_D = 3.6                       # holes for screws, pins or zip ties into the panel
PANEL_CUT = (12.0, 12.0, W - 24, H - 22)   # one cutout in the panel behind the plate (clears the window top)
MOUNTS = [(W / 2, 6.0), (W / 2, H - 6.0), (6.0, H / 2), (W - 6.0, H / 2)]   # mid-edge holes, outside the cutout


def pi_xz(px, pz_down):
    return PI_X + px, PI_TOP - pz_down


def plate():
    # plate, face at y = 0, with the lip behind it (open back)
    p = rounded_box(0, 0, 0, W, H, T, CORNER).rotate([90, 0, 0]).translate([0, T, 0])
    lip = rounded_box(0, 0, 0, W, H, RIM, CORNER) - rounded_box(RIM_WALL, RIM_WALL, -1, W - 2 * RIM_WALL, H - 2 * RIM_WALL, RIM + 2, CORNER - RIM_WALL)
    p += lip.rotate([90, 0, 0]).translate([0, T + RIM, 0])
    # screen window, chamfered by stepping it wider toward the front
    sx, sz = pi_xz(*SCREEN_C)
    p -= box(sx - WIN_W / 2, -1, sz - WIN_H / 2, WIN_W, T + 2, WIN_H)
    p -= box(sx - WIN_W / 2 - 1.5, -1, sz - WIN_H / 2 - 1.5, WIN_W + 3, 1 + 1.0, WIN_H + 3)
    # status light and button
    p -= cyl_y(LIGHT_C[0], -1, LIGHT_C[1], LIGHT_D / 2, T + 2, 64)
    p -= cyl_y(LIGHT_C[0], HALO_SKIN, LIGHT_C[1], HALO_D / 2, T, 96)   # halo pocket from the back
    p -= cyl_y(BUTTON_C[0], -1, BUTTON_C[1], BUTTON_D / 2, T + 2, 96)
    # speaker grille: rows of 3 mm holes
    gx, gz, gw, gh = GRILLE
    for zi, z in enumerate(np.arange(gz + 3, gz + gh - 2, 6.0)):
        for x in np.arange(gx + 3 + (zi % 2) * 3, gx + gw - 2, 6.0):
            p -= cyl_y(x, -1, z, 1.5, T + 2, 16)
    # standoffs for the Pi (M2.5 self-tapping, 2.1 mm pilot)
    for hx, hz in PI_HOLES:
        x, z = pi_xz(hx, hz)
        p += cyl_y(x, T, z, 3.0, STACK + 0.01) - cyl_y(x, T + 3, z, 1.05, STACK)
    # mounting holes through the plate, mid-edge inside the lip
    for x, z in MOUNTS:
        p -= cyl_y(x, -1, z, MOUNT_D / 2, T + RIM + 2)
    return p


def ghosts():
    pi = box(PI_X, T + STACK, PI_TOP - PI_H, PI_W, PCB, PI_H)
    ports = box(PI_X + PI_W - 20, T + STACK - PORTS, PI_TOP - PI_H + 2, 22, PORTS, PI_H - 4)
    sx, sz = pi_xz(*SCREEN_C)
    tft = box(sx - 19.3, T + STACK - 14, sz - 12.25, 38.6, 14, 24.5)
    return {"Pi 5": pi + ports, "Mini PiTFT": tft}


def drawing(path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, FancyBboxPatch, Rectangle
    fig, ax = plt.subplots(figsize=(11, 8.5))

    def dim(x0, y0, x1, y1, text):
        ax.annotate("", (x0, y0), (x1, y1), arrowprops=dict(arrowstyle="<->", lw=0.8))
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, text, ha="center", va="center", fontsize=8,
                bbox=dict(fc="white", ec="none", pad=1))

    ax.add_patch(FancyBboxPatch((CORNER, CORNER), W - 2 * CORNER, H - 2 * CORNER,
                                boxstyle=f"round,pad={CORNER}", fill=False, lw=1.5))
    sx, sz = pi_xz(*SCREEN_C)
    ax.add_patch(Rectangle((sx - WIN_W / 2, sz - WIN_H / 2), WIN_W, WIN_H, fill=False, lw=1.2))
    ax.text(sx, sz, f"screen\n{WIN_W:.0f} x {WIN_H:.0f}", ha="center", va="center", fontsize=8)
    ax.add_patch(Circle(LIGHT_C, LIGHT_D / 2, fill=False, lw=1.2))
    ax.add_patch(Circle(LIGHT_C, HALO_D / 2, fill=False, lw=0.8, ls="--"))
    ax.text(LIGHT_C[0], LIGHT_C[1] + HALO_D / 2 + 3, f"status light: knob d{LIGHT_D:.1f}, halo d{HALO_D:.0f} ({HALO_SKIN} thick)",
            ha="center", fontsize=8)
    ax.add_patch(Circle(BUTTON_C, BUTTON_D / 2, fill=False, lw=1.2))
    ax.text(BUTTON_C[0], BUTTON_C[1] - 13, f"button  d{BUTTON_D:.0f}", ha="center", fontsize=8)
    gx, gz, gw, gh = GRILLE
    ax.add_patch(Rectangle((gx, gz), gw, gh, fill=False, lw=0.6, ls=":"))
    ax.text(gx + gw / 2, gz + gh / 2, "speaker grille (3 mm holes)", ha="center", va="center", fontsize=7)
    ax.add_patch(Rectangle((PI_X, PI_TOP - PI_H), PI_W, PI_H, fill=False, lw=0.8, ls="--", color="green"))
    ax.text(PI_X + PI_W / 2, PI_TOP - PI_H + 4, "Pi 5 behind the plate (GPIO edge up, USB to the right)", ha="center",
            fontsize=7, color="green")
    for hx, hz in PI_HOLES:
        ax.add_patch(Circle(pi_xz(hx, hz), 3.0, fill=False, color="green"))
    cx, cz, cw, ch = PANEL_CUT
    ax.add_patch(Rectangle((cx, cz), cw, ch, fill=False, lw=1.0, ls="-.", color="tab:red"))
    ax.text(cx + cw - 2, cz + 2, f"cut the panel here: {cw:.0f} x {ch:.0f}", ha="right", fontsize=7, color="tab:red")
    for x, z in MOUNTS:
        ax.add_patch(Circle((x, z), MOUNT_D / 2, fill=False))
    dim(0, -7, W, -7, f"{W:.0f}"); dim(-7, 0, -7, H, f"{H:.0f}")
    ax.text(W / 2, H + 6, f"plate {T:.0f} thick, {RIM:.0f} mm lip behind; Pi standoffs {STACK:.0f} long (M2.5); "
            f"mounting holes d{MOUNT_D}", ha="center", fontsize=8)
    ax.set_xlim(-15, W + 8); ax.set_ylim(-15, H + 12); ax.set_aspect("equal"); ax.axis("off")
    ax.set_title("Porchlight faceplate, front view (mm). Screen position on the Pi is an estimate.")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    p = plate()
    t = to_trimesh(p)
    t.export(os.path.join(HERE, "faceplate.stl"))
    colors = {"Pi 5": (0.2, 0.6, 0.3), "Mini PiTFT": (0.12, 0.12, 0.18)}
    render([(t, (0.93, 0.90, 0.84))] + [(to_trimesh(m), colors[k]) for k, m in ghosts().items()],
           os.path.join(HERE, "faceplate.png"),
           [(15, -100, "front: screen, light, button, grille"), (25, 60, "back: Pi on standoffs, open")],
           "Faceplate (Pi and Mini PiTFT shown as blocks)")
    drawing(os.path.join(HERE, "faceplate_drawing.png"))
    print(f"faceplate: watertight={t.is_watertight}, volume={t.volume / 1000:.1f} cm3, "
          f"bounds={np.round(t.bounds, 1).tolist()}")
