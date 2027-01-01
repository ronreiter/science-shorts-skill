"""Why do hot things glow? Jiggling atoms, a glowing bar whose colour follows its temperature,
and a live Planck curve whose peak slides into the visible band as it heats."""
from kit import *  # noqa: F401,F403

BAR_C = np.array([-0.55, 2.6, 0])
TH_X = 3.35
GRAPH_O = np.array([-3.4, -4.15, 0])     # graph origin
GX, GY = 6.9, 2.6                        # graph size
NM_MAX = 3000.0


def planck(nm, T):
    lam = nm * 1e-9
    return 1 / lam ** 5 / (math.exp(min(700, 0.014388 / (lam * T))) - 1)


def curve_for(T):
    xs = np.linspace(80, NM_MAX, 160)
    ys = np.array([planck(x, T) for x in xs])
    ys = ys / ys.max()
    pts = [GRAPH_O + [x / NM_MAX * GX, y * GY, 0] for x, y in zip(xs, ys)]
    c = VMobject().set_points_smoothly(pts)
    return c.set_stroke(temp_color(T), 6)


class Video(Explainer):
    def build(self):
        heat = ValueTracker(0)
        rod = RoundedRectangle(corner_radius=0.3, width=3.6, height=0.75).set_stroke(width=0)
        rod.add_updater(lambda m: m.set_fill(temp_color(900 + 5100 * heat.get_value()), 1))
        aura = always_redraw(lambda: halo(rod.get_center(), temp_color(900 + 5100 * heat.get_value()), 1.9,
                                          opacity=0.25 + 0.5 * heat.get_value()))
        heat.add_updater(lambda m, dt: m.set_value(min(1, m.get_value() + dt / 2.6)))
        self.add(heat)
        self.hook(art=VGroup(aura, rod))
        heat.clear_updaters()
        T = ValueTracker(310)        # kelvin
        jig = ValueTracker(0.02)

        # 1. atoms in a bar of metal, jiggling faster when hotter
        bar = RoundedRectangle(corner_radius=0.25, width=5.6, height=2.3).move_to(BAR_C)
        bar.set_fill("#2B3245", 1).set_stroke("#8A94A8", 3)
        bar_glow = always_redraw(lambda: halo(BAR_C, temp_color(T.get_value()), 4.2,
                                              opacity=max(0, min(1, (T.get_value() - 900) / 2500))))
        homes = [BAR_C + [x, y, 0] for x in np.linspace(-2.3, 2.3, 8) for y in np.linspace(-0.7, 0.7, 3)]
        atoms = VGroup(*[Circle(radius=0.16).set_fill("#B8C4D9", 1).set_stroke("#FFFFFF", 1.5).move_to(h) for h in homes])
        ph = [self.rng.uniform(0, TAU) for _ in homes]

        def shake(m, dt):
            t, a = self.now, jig.get_value()
            for k, (at, h) in enumerate(zip(m, homes)):
                at.move_to(h + a * np.array([math.sin(17 * t + ph[k]), math.cos(13 * t + 2 * ph[k]), 0]))
            k = max(0, min(1, (T.get_value() - 800) / 3000))
            m.set_fill(interpolate_color(ManimColor("#B8C4D9"), temp_color(T.get_value()), k))
        atoms.add_updater(shake)
        self.at(self.b(1), FadeIn(bar, scale=0.9), LaggedStart(*[FadeIn(a, scale=0.3) for a in atoms], lag_ratio=0.03), run_time=1.0)
        self.add(bar_glow)
        self.bring_to_front(bar, atoms)
        self.at(self.w(1, "hotter") - 0.2, jig.animate.set_value(0.09), run_time=1.6)

        # thermometer
        tube = RoundedRectangle(corner_radius=0.18, width=0.36, height=3.0).move_to([TH_X, 2.75, 0]).set_fill("#111830", 1).set_stroke(INK, 2.5)
        bulb_t = Circle(radius=0.32).move_to([TH_X, 1.05, 0]).set_fill(RED, 1).set_stroke(INK, 2.5)
        merc = always_redraw(lambda: Rectangle(width=0.18, height=0.1 + 2.6 * min(1, (T.get_value() - 300) / 7500))
                             .set_fill(RED, 1).set_stroke(width=0).align_to(bulb_t.get_top() + DOWN * 0.1, DOWN).set_x(TH_X))
        reading = always_redraw(lambda: text(f"{T.get_value() - 273:,.0f} °C", 0.3, INK, HEAD).next_to(tube, UP, buff=0.18))
        self.at(self.w(1, "hotter") + 0.3, FadeIn(tube), FadeIn(bulb_t), FadeIn(merc), FadeIn(reading), run_time=0.6)

        # 2. jiggling charges give off light - even you
        waves = VGroup(*[wave_path(BAR_C + [x, 1.25, 0], BAR_C + [x + 0.2, 2.3, 0], "#C0392B", 3, 0.08, 3) for x in (-1.8, 0, 1.8)])
        waves.set_opacity(0.7)
        self.at(self.w(2, "light") - 0.3, LaggedStart(*[Create(w) for w in waves], lag_ratio=0.2), run_time=1.0)
        person = VGroup(Circle(radius=0.3).set_fill("#E07A5F", 1).set_stroke(width=0),
                        RoundedRectangle(corner_radius=0.3, width=0.9, height=1.2).set_fill("#E07A5F", 1).set_stroke(width=0).shift(DOWN * 0.9))
        person.move_to([3.0, -0.3, 0])
        ir = VGroup(*[Arc(radius=0.6 + 0.3 * k, start_angle=-PI / 4, angle=PI / 2).set_stroke("#FF4D5E", 4, 0.7 - 0.18 * k)
                      .move_arc_center_to(person[0].get_center() + DOWN * 0.5) for k in range(3)])
        self.at(self.w(2, "you") - 0.4, FadeIn(person, shift=LEFT * 0.3), run_time=0.6)
        self.play(LaggedStart(*[Create(a) for a in ir], lag_ratio=0.2), run_time=0.8)

        # 3. infrared: invisible
        tag = chip("infrared: invisible", "#FF4D5E", 0.32).move_to([0.2, -0.3, 0])
        self.at(self.w(3, "infrared") - 0.3, FadeIn(tag, shift=UP * 0.2), FadeOut(waves), run_time=0.6)
        self.at(self.w(3, "invisible"), ir.animate.set_stroke(opacity=0.12), run_time=0.8)

        # 4. heat the metal: it starts to glow red. Graph appears
        axes_x = Arrow(GRAPH_O, GRAPH_O + [GX + 0.3, 0, 0], buff=0, stroke_width=3, color=DIM, max_tip_length_to_length_ratio=0.03)
        axes_y = Line(GRAPH_O, GRAPH_O + [0, GY + 0.2, 0]).set_stroke(DIM, 3)
        vis = spectrum(GX * 300 / NM_MAX, 0.16).move_to(GRAPH_O + [GX * 550 / NM_MAX, -0.2, 0])
        vl = label("visible", 0.22, INK).next_to(vis, DOWN, buff=0.08)
        irl = label("infrared  →", 0.22, DIM).move_to(GRAPH_O + [GX * 0.62, -0.28, 0])
        curve = always_redraw(lambda: curve_for(T.get_value()))
        peak = always_redraw(lambda: glow_dot(GRAPH_O + [min(GX, GX * 2.898e6 / T.get_value() / NM_MAX), GY, 0],
                                              temp_color(T.get_value()), 0.08, 3))
        self.at(self.b(4), FadeOut(tag), FadeOut(person), FadeOut(ir), Create(axes_x), Create(axes_y), FadeIn(vis), FadeIn(vl),
                FadeIn(irl), run_time=0.8)
        self.add(curve, peak)
        self.at(self.w(4, "heat") + 0.2, T.animate.set_value(1300), jig.animate.set_value(0.14), run_time=2.2)

        # 5. hotter: peak slides to shorter waves, orange -> yellow -> white
        self.at(self.w(5, "slides") - 0.4, T.animate.set_value(2400), run_time=1.6)
        self.at(self.w(5, "orange") - 0.2, T.animate.set_value(3200), run_time=0.8)
        self.at(self.w(5, "yellow") - 0.2, T.animate.set_value(4200), run_time=0.8)
        self.at(self.w(5, "white") - 0.2, T.animate.set_value(6000), jig.animate.set_value(0.18), run_time=1.0)

        # 6. name it
        name = chip("black body radiation", ACCENT, 0.36).move_to([-0.4, 0.35, 0])
        rule = label("colour depends only on temperature", 0.27, INK).next_to(name, DOWN, buff=0.22)
        self.at(self.w(6, "black") - 0.3, FadeIn(name, shift=UP * 0.2), run_time=0.6)
        self.at(self.w(6, "depends") - 0.2, FadeIn(rule), run_time=0.6)

        # 7-8. read a star's temperature from its colour
        self.at(self.b(7) - 0.1, *[FadeOut(m) for m in (bar, atoms, bar_glow, tube, bulb_t, merc, reading, name, rule)], run_time=0.6)
        self.remove(bar_glow, merc, reading)
        stars = VGroup()
        for x, k, s in [(-2.6, 3000, 0.42), (0, 5800, 0.5), (2.6, 11000, 0.46)]:
            stars.add(glow_dot([x, 2.3, 0], temp_color(k), s, 3.2, 0.9))
        names = VGroup(*[label(t, 0.3, temp_color(k)).move_to([x, 0.95, 0]) for x, t, k in
                         [(-2.6, "3,000 °C", 3000), (0, "5,500 °C", 5800), (2.6, "10,000+ °C", 11000)]])
        self.at(self.w(7, "star's") - 0.2, LaggedStart(*[GrowFromCenter(s) for s in stars], lag_ratio=0.25), run_time=1.2)
        self.at(self.w(8, "red") - 0.2, FadeIn(names[0], shift=UP * 0.2), T.animate.set_value(3300), run_time=0.8)
        self.play(FadeIn(names[1], shift=UP * 0.2), run_time=0.5)
        self.at(self.w(8, "blue") - 0.2, FadeIn(names[2], shift=UP * 0.2), T.animate.set_value(11000),
                Flash(stars[2].get_center(), color=temp_color(11000), flash_radius=0.9, num_lines=14), run_time=1.0)
        self.outro()
