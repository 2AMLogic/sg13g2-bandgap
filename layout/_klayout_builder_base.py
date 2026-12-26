"""Shared ``klayout.db`` drawing primitives common to every PDK-specific
``layout/common*.py`` module -- the byte-identical ``Builder`` methods and
``route_h``/``route_v`` free functions factored out per issue #78. Nothing
PDK-specific lives here; each variant still owns its own ``LAYER_NAMES``
table and subclasses :class:`BuilderBase` to add its own drawing methods.
"""

from __future__ import annotations

import hashlib
import json
import os

import klayout.db as kdb

#: The leaf-hash sidecar an assembly top's generator writes beside its GDS
#: (issue #588): ``{"schema_version": 1, "leaves": [{"path": ..., "sha256":
#: ...}, ...]}``, binding the committed top to the exact bytes of each leaf
#: GDS it read. ``.github/scripts/check_evidence_formats.py`` re-derives every
#: hash on each push/PR, so an edited leaf plus a subset regeneration can no
#: longer land ``hygiene``-green with a top that no longer matches its own
#: leaves. The name is duplicated in the checker on purpose: the checker is
#: deliberately independent of the producers it polices and must not import
#: from ``layout/``.
SIDECAR_NAME = "leaf_inputs.json"


def write_leaf_inputs_sidecar(top_gds_path: str, leaf_gds_paths: list[str]) -> str:
    """Write :data:`SIDECAR_NAME` beside ``top_gds_path``, hashing each leaf GDS.

    Called from an assembly top's ``__main__`` block right after
    ``builder.write(OUTPUT)`` with the same leaf paths ``build()`` just
    ``layout.read()`` -- the recorded sha256 is therefore of the exact bytes
    embedded into the top. Output is deterministic for unchanged leaves
    (paths sorted, ``indent=2``, ``sort_keys=True``, one trailing newline),
    so re-running the generator leaves ``git diff`` empty exactly as the GDS
    itself does.

    Returns the sidecar's path (printed by the caller beside the GDS line).
    """
    top_dir = os.path.dirname(os.path.abspath(top_gds_path))
    entries = []
    for leaf in leaf_gds_paths:
        leaf_abs = os.path.abspath(leaf)
        digest = hashlib.sha256()
        with open(leaf_abs, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        entries.append(
            {"path": os.path.relpath(leaf_abs, top_dir), "sha256": digest.hexdigest()}
        )
    entries.sort(key=lambda entry: entry["path"])
    sidecar = os.path.join(top_dir, SIDECAR_NAME)
    with open(sidecar, "w", encoding="utf-8") as handle:
        json.dump({"schema_version": 1, "leaves": entries}, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return sidecar


class BuilderBase:
    """``kdb.Layout``/cell/layer setup plus box/write primitives, in microns
    (converted to ``dbu = 0.001``, i.e. 1 nm, database units by rounding)."""

    def __init__(
        self,
        top_cell: str,
        layer_names: dict[tuple[int, int], str],
        layout: kdb.Layout | None = None,
    ) -> None:
        if layout is None:
            layout = kdb.Layout()
            layout.dbu = 0.001
        self.layout = layout
        self.cell = self.layout.create_cell(top_cell)
        self._layers: dict[tuple[int, int], int] = {}
        for pair, name in layer_names.items():
            index = self.layout.layer(*pair)
            self.layout.set_info(index, kdb.LayerInfo(pair[0], pair[1], name))
            self._layers[pair] = index

    def _u(self, value_um: float) -> int:
        return int(round(value_um / self.layout.dbu))

    def box(self, layer: tuple[int, int], x0: float, y0: float, x1: float, y1: float) -> None:
        idx = self._layers[layer]
        self.cell.shapes(idx).insert(
            kdb.Box(self._u(x0), self._u(y0), self._u(x1), self._u(y1))
        )

    def write(self, path: str) -> None:
        opts = kdb.SaveLayoutOptions()
        opts.gds2_write_timestamps = False
        self.layout.write(path, opts)


def _shift(box: tuple[float, float, float, float], dx: float, dy: float) -> tuple[float, float, float, float]:
    """Translate a ``(x0, y0, x1, y1)`` box by ``(dx, dy)`` -- pure, no PDK
    dependency. Both ``layout/bandgap_top/generate.py`` (SG13G2) and
    ``layout/sg13cmos5l-bandgap_top/generate.py`` (SG13CMOS5L) use this to
    shift a leaf cell's locally-read port boxes into the top-level
    assembly's shared coordinate system (issue #207)."""
    x0, y0, x1, y1 = box
    return (x0 + dx, y0 + dy, x1 + dx, y1 + dy)


def _assert_column_pitch(
    columns: list[tuple[str, float]],
    min_pitch_um: float,
    riser_layer_name: str,
) -> None:
    """Fail the generator if two **different** nets' riser columns come
    within ``min_pitch_um`` of each other.

    This is the machine-checked half of each ``bandgap_top`` assembly's own
    two-row routing invariant (see each variant's own ``generate.py``
    docstring, rule 3): under the pre-#177 single-row floorplan it was
    structurally impossible for two cells' risers to share a column, because
    the three cells occupied disjoint x-ranges; with two rows every riser
    passes through the *same* routing channel on its way to its own bus, so
    column collisions between cells are now possible and would be a real
    short that `klt drc` cannot see (two overlapping same-layer shapes merge
    into one clean polygon rather than violating a width/space rule).

    Same-net entries are exempt: two risers of one net *may* share a column
    (they would simply merge, which is what the bus does anyway).

    ``min_pitch_um`` is each caller's own ``MIN_COLUMN_PITCH_UM`` (read from
    that module's own docstring/rule table, so it stays defined locally
    there rather than here). ``riser_layer_name`` is interpolated into the
    error message only -- ``"Metal2"`` for SG13G2, ``"GatPoly"`` for
    SG13CMOS5L, per each PDK's own riser-layer choice; the algorithm itself
    has no layer dependency (issue #207)."""
    for i, (net_a, x_a) in enumerate(columns):
        for net_b, x_b in columns[i + 1 :]:
            if net_a == net_b:
                continue
            if abs(x_a - x_b) < min_pitch_um:
                raise AssertionError(
                    f"riser columns for nets {net_a!r} (x={x_a}) and {net_b!r} "
                    f"(x={x_b}) are {abs(x_a - x_b)}um apart, under this "
                    f"module's own {min_pitch_um}um floor -- two "
                    f"different nets' {riser_layer_name} risers now share the "
                    "routing channel and would merge (see _assert_column_pitch)"
                )


def route_h(b: BuilderBase, layer: tuple[int, int], y_center: float, x0: float, x1: float, width: float = 0.3) -> None:
    """Horizontal routing bar on ``layer`` at ``y_center``, spanning
    ``[x0, x1]`` (order-independent), ``width`` microns tall."""
    half = width / 2
    b.box(layer, min(x0, x1), y_center - half, max(x0, x1), y_center + half)


def route_v(b: BuilderBase, layer: tuple[int, int], x_center: float, y0: float, y1: float, width: float = 0.3) -> None:
    """Vertical routing bar on ``layer`` at ``x_center``, spanning
    ``[y0, y1]`` (order-independent), ``width`` microns wide -- the
    vertical-leg counterpart of :func:`route_h`."""
    half = width / 2
    b.box(layer, x_center - half, min(y0, y1), x_center + half, max(y0, y1))
