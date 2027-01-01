"""Why is the sky blue? White light = all colours; air molecules scatter short blue waves far more
than red (Rayleigh, ~1/λ⁴); at sunset the long path through air strips the blue out."""
from kit import *  # noqa: F401,F403

RAINBOW = ["#FF1744", "#FF9100", "#FFEA00", "#00E676", "#00B0FF", "#3D5AFE", "#7F00FF"]
SUN_AT = np.array([-3.1, 4.55, 0])
GROUND_Y = -3.3


def molecule(p):
    a = Circle(radius=0.085).set_fill("#9FB3D9", 1).set_stroke(width=0).move_to(p + LEFT * 0.07)
    b = a.copy().move_to(p + RIGHT * 0.07)
    return VGroup(a, b).rotate(random.uniform(0, PI))


class Video(Explainer):
    def build(self):
        win = Circle(radius=1.55).set_fill(["#7EC8FF", "#2D7FF9", "#123F9E"], 1).set_stroke("#DDEBFF", 3)
        win.set_sheen_direction(DOWN)
        hill = Intersection(Ellipse(width=4.2, height=1.8).move_to([0.4, -1.55, 0]), Circle(radius=1.55)).set_fill("#2E8B57", 1).set_stroke(width=0)
        disc = VGroup(halo([-0.6, 0.65, 0], "#FFF6D8", 0.7, 0.6), Circle(radius=0.28).set_fill("#FFF6D8", 1).set_stroke(width=0).move_to([-0.6, 0.65, 0]))
        self.hook(art=VGroup(win, hill, disc))

        # 1. white light is every colour: a prism
        prism = Triangle().scale(1.05).move_to([-0.3, 2.4, 0]).set_fill("#9FD8FF", 0.15).set_stroke(INK, 3)
        beam = Line([-4.6, 1.9, 0], [-0.75, 2.3, 0]).set_stroke(WHITE, 9)
        fan = VGroup(*[Line([0.15, 2.4, 0], [4.6, 3.5 - 0.36 * k, 0]).set_stroke(c, 7) for k, c in enumerate(RAINBOW)])
        self.at(self.b(1), DrawBorderThenFill(prism), run_time=0.7)
        beam_g = glow(beam, WHITE, 6, 0.3, 0.6)
        self.play(Create(beam), FadeIn(beam_g), run_time=0.6)
        self.at(self.w(1, "every") - 0.2, LaggedStart(*[Create(f) for f in fan], lag_ratio=0.08), run_time=1.0)
        lr = label("red", 0.28, RAINBOW[0]).next_to(fan[0].get_end(), UP, buff=0.1).shift(LEFT * 0.4)
        lv = label("violet", 0.28, RAINBOW[-1]).next_to(fan[-1].get_end(), DOWN, buff=0.1).shift(LEFT * 0.4)
        self.at(self.w(1, "red") - 0.2, FadeIn(lr), run_time=0.4)
        self.at(self.w(1, "violet") - 0.2, FadeIn(lv), run_time=0.4)

        # 2. red waves are long, blue waves are short
        phase = ValueTracker(0)
        phase.add_updater(lambda m, dt: m.increment_value(dt * 3.0))
        self.add(phase)
        red_w = always_redraw(lambda: ParametricFunction(lambda t: [t, 3.0 + 0.4 * math.sin(2 * PI * t / 2.6 - phase.get_value()), 0],
                                                          t_range=[-3.6, 3.6, 0.02]).set_stroke(RAINBOW[0], 6))
        blue_w = always_redraw(lambda: ParametricFunction(lambda t: [t, 0.8 + 0.4 * math.sin(2 * PI * t / 0.75 - phase.get_value() * 1.6), 0],
                                                           t_range=[-3.6, 3.6, 0.01]).set_stroke(RAINBOW[5], 6))
        rl = label("long", 0.32, RAINBOW[0]).move_to([0, 3.85, 0])
        bl = label("short", 0.32, RAINBOW[5]).move_to([0, 1.65, 0])
        self.at(self.b(2) - 0.1, *[FadeOut(m) for m in (prism, beam, beam_g, fan, lr, lv)], run_time=0.5)
        self.at(self.w(2, "red") - 0.2, Create(red_w), run_time=0.6)
        self.add(red_w)
        self.play(FadeIn(rl), run_time=0.3)
        self.at(self.w(2, "blue") - 0.2, Create(blue_w), run_time=0.6)
        self.add(blue_w)
        self.play(FadeIn(bl), run_time=0.3)

        # 3. sunlight meets the air's molecules
        sky = Rectangle(width=9.2, height=10).move_to([0, 1.7, 0]).set_fill([RAINBOW[4], "#0B1640"], 0).set_stroke(width=0)
        sky.set_sheen_direction(DOWN)
        ground = Rectangle(width=9.2, height=2.2).move_to([0, GROUND_Y - 1.1, 0]).set_fill(["#1E5631", "#0B2414"], 1).set_stroke(width=0)
        ground.set_sheen_direction(DOWN)
        s = sun(0.55, SUN_AT)
        random.seed(3)
        mpos = [np.array([self.rng.uniform(-3.8, 3.9), self.rng.uniform(-2.5, 3.6), 0]) for _ in range(22)]
        mols = VGroup(*[molecule(p) for p in mpos])
        self.at(self.b(3) - 0.1, FadeOut(red_w), FadeOut(blue_w), FadeOut(rl), FadeOut(bl), run_time=0.5)
        self.add(sky)
        self.play(FadeIn(ground, shift=UP * 0.3), FadeIn(s, scale=0.6), run_time=0.8)
        self.bring_to_front(s)
        mtag = chip("nitrogen & oxygen molecules", "#9FB3D9", 0.28).move_to([0.6, -2.6, 0])
        self.at(self.w(3, "molecules") - 0.6, LaggedStart(*[FadeIn(m, scale=0.4) for m in mols], lag_ratio=0.04), FadeIn(mtag), run_time=1.0)

        # 4. blue scatters, red goes straight
        parts = []
        for k in range(10):
            red = k % 2 == 0
            col = RAINBOW[0] if red else RAINBOW[5]
            m = mpos[(k * 3) % len(mpos)]
            if red:
                path = [SUN_AT, SUN_AT + (np.array([2.5 + 0.3 * k, GROUND_Y, 0]) - SUN_AT)]
            else:
                ang = self.rng.uniform(0, TAU)
                path = [SUN_AT, m, m + 3.2 * np.array([math.cos(ang), math.sin(ang), 0])]
            d = glow_dot(SUN_AT, col, 0.07, 3)
            set_alpha(d, 1)
            parts.append((d, path, k / 10))
        t_p = self.w(4, "scatter") - 0.3
        dots = VGroup(*[p[0] for p in parts])

        def move(mob, dt):
            for d, path, off in parts:
                a = ((self.now - t_p) * 0.42 + off) % 1
                segs = len(path) - 1
                u = a * segs
                j = min(int(u), segs - 1)
                d.move_to(path[j] + (path[j + 1] - path[j]) * (u - j))
                set_alpha(d, min(1, a * 8, (1 - a) * 6))
        self.until(t_p)
        self.play(FadeOut(mtag), run_time=0.3)
        dots.add_updater(move)
        self.add(dots)

        # 5. five times more: blue reaches you from every direction
        five = chip("blue scatters ~5× more", RAINBOW[4], 0.32).move_to([0.9, 4.75, 0])
        eye = VGroup(Circle(radius=0.28).set_fill("#F2C6A0", 1).set_stroke(width=0),
                     RoundedRectangle(corner_radius=0.25, width=0.8, height=1.0).set_fill("#F2C6A0", 1).set_stroke(width=0).shift(DOWN * 0.75))
        eye.move_to([0.8, GROUND_Y + 0.85, 0])
        rays = VGroup(*[DashedLine(mpos[i], eye[0].get_center(), dash_length=0.1).set_stroke(RAINBOW[4], 2.5, 0.8)
                        for i in range(0, 22, 3)])
        self.at(self.w(5, "five") - 0.3, FadeIn(five, shift=DOWN * 0.2), run_time=0.5)
        self.at(self.w(5, "bounces") - 0.2, sky.animate.set_fill(opacity=0.55), run_time=1.6)
        self.at(self.w(5, "eyes") - 0.4, FadeIn(eye, shift=UP * 0.3), run_time=0.4)
        self.play(LaggedStart(*[Create(r) for r in rays], lag_ratio=0.1), run_time=1.0)

        # 6. sunset: a much longer path through the air
        self.at(self.b(6) - 0.1, *[FadeOut(m) for m in (sky, ground, s, mols, dots, five, eye, rays)], run_time=0.6)
        dots.clear_updaters()
        self.remove(dots)
        E = np.array([0, -10.2, 0])
        earth = Circle(radius=8.0).move_to(E).set_fill(["#1E5631", "#0B2414"], 1).set_stroke(width=0)
        air = Annulus(inner_radius=8.0, outer_radius=9.4).move_to(E).set_fill(RAINBOW[4], 0.22).set_stroke(RAINBOW[4], 2, 0.4)
        obs = E + [0, 8.0, 0]
        you = Dot(obs, radius=0.12, color=ACCENT)
        yl = label("you", 0.26, ACCENT).next_to(you, DOWN, buff=0.12)
        noon = Arrow(obs + [0, 4.6, 0], obs + [0, 0.15, 0], buff=0, color=WHITE, stroke_width=5)
        enter = E + 9.4 * np.array([math.cos(math.radians(117)), math.sin(math.radians(117)), 0])
        grazing = Line(enter + (enter - obs) / np.linalg.norm(enter - obs) * 0.6, obs).set_stroke(ORANGE, 6)
        nl = label("noon: short trip", 0.26, INK).next_to(noon, RIGHT, buff=0.15).shift(UP * 1.4)
        gl = label("sunset: long trip", 0.28, ORANGE).move_to([-1.3, -0.2, 0])
        self.at(self.b(6) + 0.3, FadeIn(earth, shift=UP * 0.5), FadeIn(air), FadeIn(you), FadeIn(yl), run_time=0.8)
        self.play(GrowArrow(noon), FadeIn(nl), run_time=0.6)
        self.at(self.w(6, "much") - 0.3, Create(grazing), FadeIn(gl), run_time=1.0)

        # 7. blue gets scattered away on the way; red and orange arrive
        g0, g1 = grazing.get_start(), grazing.get_end()
        peel = VGroup()
        for k in range(5):
            p = g0 + (g1 - g0) * (0.15 + 0.15 * k)
            peel.add(Arrow(p, p + [0.25 - 0.1 * k, 0.9, 0], buff=0, color=RAINBOW[5], stroke_width=4, max_tip_length_to_length_ratio=0.3))
        sunset_sky = Rectangle(width=9.2, height=9).move_to([0, 2.5, 0]).set_fill(["#FF6B35", "#2B0F3A"], 0).set_stroke(width=0)
        sunset_sky.set_sheen_direction(UP)
        self.add(sunset_sky)
        self.bring_to_back(sunset_sky)
        self.bring_to_back(self.bg)
        self.at(self.w(7, "blue") - 0.3, LaggedStart(*[GrowArrow(a) for a in peel], lag_ratio=0.15), run_time=1.0)
        self.at(self.w(7, "reds") - 0.3, grazing.animate.set_stroke(RED, 7), sunset_sky.animate.set_fill(opacity=0.6), run_time=1.2)

        # 8. why not violet?
        bar = spectrum(6.4, 0.45).move_to([0, 3.4, 0])
        vtag = VGroup(label("less violet in sunlight", 0.26, RAINBOW[-1]), label("eyes less sensitive to it", 0.26, RAINBOW[-1]))
        vtag.arrange(DOWN, buff=0.12, aligned_edge=LEFT).next_to(bar, DOWN, buff=0.25).align_to(bar, LEFT)
        ring = SurroundingRectangle(Rectangle(width=0.9, height=0.45).move_to(bar.get_left() + RIGHT * 0.45), color=WHITE, buff=0.05)
        self.at(self.w(8, "violet") - 0.4, FadeIn(bar, shift=DOWN * 0.2), run_time=0.6)
        self.play(Create(ring), run_time=0.4)
        self.at(self.w(8, "less") - 0.3, FadeIn(vtag[0]), run_time=0.4)
        self.at(self.w(8, "eyes") - 0.3, FadeIn(vtag[1]), run_time=0.4)
        self.outro()
