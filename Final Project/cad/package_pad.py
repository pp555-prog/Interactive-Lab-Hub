"""Package pad: the marked drop-off spot with the VCNL4040 looking up through it.

    uv run --with manifold3d --with trimesh --with matplotlib --with numpy python package_pad.py

Writes package_pad.stl, package_pad.png (views) and package_pad_drawing.png.

The SparkFun VCNL4040 board (SEN-15177) is 25.4 x 25.4 x 1.6 mm with the sensor
chip in the centre, two 3.3 mm holes along one edge (2.54 mm in from the sides
and that edge) and right-angle Qwiic sockets on the left and right edges at
mid-height. Source: SparkFun's board file in github.com/sparkfun/Qwiic_Proximity_Sensor.

The board sits in a pocket under a thin top skin, components up, screwed from
below into two bosses (M3 or 4-40 self-tapping, or foam tape). A window in the
skin lets the sensor see the package; a solid cover would reflect its infrared
back into it. The cable leaves through a channel in the underside.

Print upside down (top face on the bed): flat top, no supports. Dark PLA is
better than white near the window because it reflects less infrared.
"""
import os

import numpy as np

from cadkit import box, cyl_z, rounded_box, to_trimesh, render

HERE = os.path.dirname(os.path.abspath(__file__))

# --- parameters (mm) -------------------------------------------------------------------
PAD, H, CORNER = 120.0, 8.0, 8.0     # pad footprint, height, corner radius
SKIN = 1.2                           # top skin over the sensor (thin keeps the package close)
BOARD, PCB = 25.4, 1.6               # SparkFun VCNL4040 board
FIT = 0.4                            # clearance around the board
CLEAR = 3.2                          # room above the board for the Qwiic sockets (~2.9 tall)
HOLES = [(2.54, 22.86), (22.86, 22.86)]   # from the board's corner (board file)
WIN_X, WIN_Y = 14.0, 12.0            # window over the chip; wide so the skin edge stays out of the emitter's cone
CABLE_W = 10.0                       # channel for the Qwiic plug and cable
GROOVE_W, GROOVE_D = 2.0, 0.6        # "place here" marks on the top
MARK = 96.0                          # square outline
RING_R = 16.0                        # ring around the window

CX = CY = PAD / 2
BX, BY = CX - BOARD / 2, CY - BOARD / 2    # board corner
TOP = H                                    # top surface
UNDER_SKIN = H - SKIN                      # underside of the skin
BOARD_TOP = UNDER_SKIN - CLEAR             # board's component side rests here
BOARD_BOTTOM = BOARD_TOP - PCB


def pad():
    p = rounded_box(0, 0, 0, PAD, PAD, H, CORNER)
    # pocket under the skin for the board and its sockets, open at the bottom
    s = BOARD + 2 * FIT
    p -= box(CX - s / 2, CY - s / 2, -1, s, s, UNDER_SKIN + 1)
    # two bosses the board screws up against, and a ledge on the opposite edge
    for hx, hy in HOLES:
        x, y = BX + hx, BY + hy
        p += cyl_z(x, y, BOARD_TOP, 2.6, CLEAR + 0.01) - cyl_z(x, y, BOARD_TOP - 1, 1.25, CLEAR - 0.5)
    p += box(CX - s / 2, CY - s / 2, BOARD_TOP, s, FIT + 1.5, CLEAR + 0.01)
    # cable channel from the pocket to the +x edge (the sockets point sideways)
    p -= box(CX + s / 2 - 1, CY - CABLE_W / 2, -1, PAD, CABLE_W, UNDER_SKIN + 1)
    # window over the chip
    p -= box(CX - WIN_X / 2, CY - WIN_Y / 2, UNDER_SKIN - 1, WIN_X, WIN_Y, SKIN + 2)
    # "place here" grooves on the top: square outline and a ring round the window
    outer = box(CX - MARK / 2, CY - MARK / 2, TOP - GROOVE_D, MARK, MARK, GROOVE_D + 1)
    inner = box(CX - MARK / 2 + GROOVE_W, CY - MARK / 2 + GROOVE_W, TOP - GROOVE_D - 1,
                MARK - 2 * GROOVE_W, MARK - 2 * GROOVE_W, GROOVE_D + 3)
    p -= outer - inner
    p -= cyl_z(CX, CY, TOP - GROOVE_D, RING_R, GROOVE_D + 1, 96) - cyl_z(CX, CY, TOP - GROOVE_D - 1, RING_R - GROOVE_W, GROOVE_D + 3, 96)
    return p


def board_ghost():
    """The sensor board, for the preview only."""
    b = box(BX, BY, BOARD_BOTTOM, BOARD, BOARD, PCB)
    b += box(CX - 2.3, CY - 1.0, BOARD_TOP, 4.6, 2.0, 1.0)        # VCNL4040 chip
    for sx in (BX + 0.5, BX + BOARD - 4.5):                          # Qwiic sockets
        b += box(sx, CY - 3.0, BOARD_TOP, 4.0, 6.0, 2.9)
    return b


def drawing(path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, FancyBboxPatch, Rectangle
    fig, axs = plt.subplots(1, 2, figsize=(14, 6.5))

    def dim(ax, x0, y0, x1, y1, text):
        ax.annotate("", (x0, y0), (x1, y1), arrowprops=dict(arrowstyle="<->", lw=0.8))
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, text, ha="center", va="center", fontsize=8,
                bbox=dict(fc="white", ec="none", pad=1))

    a = axs[0]; a.set_title("Top view")
    a.add_patch(FancyBboxPatch((CORNER, CORNER), PAD - 2 * CORNER, PAD - 2 * CORNER,
                               boxstyle=f"round,pad={CORNER}", fill=False, lw=1.5))
    a.add_patch(Rectangle((CX - MARK / 2, CY - MARK / 2), MARK, MARK, fill=False, lw=0.8, color="gray"))
    a.add_patch(Circle((CX, CY), RING_R, fill=False, lw=0.8, color="gray"))
    a.add_patch(Rectangle((CX - WIN_X / 2, CY - WIN_Y / 2), WIN_X, WIN_Y, fill=False, lw=1.2))
    s = BOARD + 2 * FIT
    a.add_patch(Rectangle((CX - s / 2, CY - s / 2), s, s, fill=False, lw=0.8, ls="--"))
    a.add_patch(Rectangle((CX + s / 2, CY - CABLE_W / 2), PAD - CX - s / 2, CABLE_W, fill=False, lw=0.8, ls="--"))
    dim(a, 0, -7, PAD, -7, f"{PAD:.0f}"); dim(a, -7, 0, -7, PAD, f"{PAD:.0f}")
    dim(a, CX - WIN_X / 2, CY + WIN_Y / 2 + 4, CX + WIN_X / 2, CY + WIN_Y / 2 + 4, f"window {WIN_X:.0f} x {WIN_Y:.0f}")
    a.text(CX, CY - MARK / 2 + 5, f"grooves {GROOVE_W:.0f} wide, {GROOVE_D} deep: square {MARK:.0f}, ring r{RING_R:.0f}",
           ha="center", fontsize=7, color="gray")
    a.text(CX + s / 2 + 20, CY, "cable channel\n(underside)", ha="center", va="center", fontsize=7)
    a.text(CX, CY - s / 2 - 4, "board pocket (underside, dashed)", ha="center", fontsize=7)
    a.set_xlim(-15, PAD + 8); a.set_ylim(-15, PAD + 8)

    a = axs[1]; a.set_title("Section through the centre (x-z), printed upside down")
    a.add_patch(Rectangle((0, 0), PAD, H, fill=False, lw=1.5))
    a.add_patch(Rectangle((CX - s / 2, 0), s, UNDER_SKIN, color="white", ec="black", lw=0.8))
    a.add_patch(Rectangle((CX + s / 2, 0), PAD - CX - s / 2, UNDER_SKIN, color="white", ec="black", lw=0.8, ls="--"))
    a.add_patch(Rectangle((CX - WIN_X / 2, UNDER_SKIN), WIN_X, SKIN, color="white", ec="black", lw=0.8))
    a.add_patch(Rectangle((BX, BOARD_BOTTOM), BOARD, PCB, color="green", alpha=0.5))
    a.add_patch(Rectangle((CX - 2.3, BOARD_TOP), 4.6, 1.0, color="black"))
    dim(a, -5, 0, -5, H, f"{H:.0f}")
    dim(a, CX + 18, UNDER_SKIN, CX + 18, H, f"skin {SKIN}")
    dim(a, CX - 22, BOARD_TOP, CX - 22, UNDER_SKIN, f"{CLEAR}")
    a.text(CX, BOARD_BOTTOM - 1.2, "sensor board, chip up", ha="center", fontsize=7)
    a.text(CX, H + 2.0, f"chip to package: about {H - BOARD_TOP - 1.0:.1f} mm", ha="center", fontsize=8)
    a.set_xlim(-10, PAD + 5); a.set_ylim(-6, H + 6)
    axs[0].set_aspect("equal"); axs[1].set_aspect(4)
    for a in axs:
        a.axis("off")
    fig.suptitle("Porchlight package pad: dimensions in mm (section view stretched 4x vertically)")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    p = pad()
    t = to_trimesh(p)
    t.export(os.path.join(HERE, "package_pad.stl"))
    render([(t, (0.25, 0.25, 0.28)), (to_trimesh(board_ghost()), (0.2, 0.6, 0.3))], os.path.join(HERE, "package_pad.png"),
           [(35, -60, "top: window, square and ring marks"), (-40, -60, "underside: board pocket and cable channel")],
           "Package pad (sensor board shown in green)")
    drawing(os.path.join(HERE, "package_pad_drawing.png"))
    print(f"package_pad: watertight={t.is_watertight}, volume={t.volume / 1000:.1f} cm3, "
          f"bounds={np.round(t.bounds, 1).tolist()}")
