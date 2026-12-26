"""Part weights: the volume and surface area of the selected parts (or all of them), each one's weight in its own
material (right-click ▸ Material…), and what they would all weigh in common materials of the material library."""

from freeshape import kernel as K, materials as M

COMMON = ["s235jr", "1.4301", "en_aw_6082_t6", "cuzn39pb3", "print_pla", "print_petg", "print_abs", "timber_c24"]


def _mass(g):
    return f"{g / 1000:.3g} kg" if g >= 1000 else f"{g:.1f} g"


def register(api):
    api.info(name="Part weights", version="1.1",
             description="Volume, area and weight of parts in their own material and in common materials")
    def run(ctx):
        st = ctx.state
        if st is None or not st.parts:
            ctx.message("There are no parts in this Part Studio.")
            return
        parts = ctx.selected_parts() or list(st.parts.values())
        own = getattr(ctx.doc, "part_material", None)
        rows = []
        total = own_total = 0.0
        without = 0
        for p in parts:
            mp = K.mass_props(p.shape)
            v, a = mp["volume"], mp["area"]
            total += v
            chosen = {k: x for k, x in own(p.id).items() if x} if own else {}
            g = M.chosen_mass(v, a, chosen) if chosen else None
            if g is None:
                without += 1
            else:
                own_total += g
            rows.append(f"<tr><td>{p.name}</td><td align=right>{v / 1000:.2f} cm³</td>"
                        f"<td>{M.chosen_text(chosen) or '—'}</td><td align=right>{_mass(g) if g is not None else ''}"
                        f"</td></tr>")
        lib = M.materials()
        mats = "".join(f"<tr><td>{M.shown_name(lib[m])}</td><td align=right>{_mass(total / 1000 * M.density(lib[m]))}"
                       f"</td></tr>" for m in COMMON if m in lib and M.density(lib[m]))
        text = f"<b>{len(parts)} part{'s' if len(parts) != 1 else ''}</b><table>{''.join(rows)}</table>" \
               f"<p><b>Total {total / 1000:.2f} cm³</b>"
        if own_total:
            text += f" — {_mass(own_total)} in their own materials" + \
                    (f" ({without} without a material left out)" if without else "")
        text += f"</p><p>All of it in:</p><table>{mats}</table>"
        ctx.message(text, title="Part weights")

    api.add_command("Part weights…", run)
