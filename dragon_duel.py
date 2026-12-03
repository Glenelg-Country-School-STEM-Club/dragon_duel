"""
DRAGON DUEL - a 2-player, same-keyboard, head-to-head arena shooter.
fkfdffdf55                                                                                          
Requires:  pip install pygame
Run:       python dragon_duel.py
zzzx 155ZqqqqQrkiwasq62     k

PLAYER 1 (cyan)              PLAYER 2 (pink)
  W        thrust              UP       thrust
  S        reverse             DOWN     reverse
  A / D    rotate              LEFT / RIGHT  rotate
  SPACE/F  fire                ENTER / RIGHT CTRL / NUM 0  fire
                                                                                                                     
Bullets bounce off walls (twice) - and after a bounce they can hit YOU too!rf
Grab power-ups:  R = rapid fire,  3 = triple shot,  S = shield,  + = heal
First to 3 round wins takes the match.   F11 = fullscreen,  ESC = quit
"""
import math
import random
import sys
from array import array

import pygame

# ---------------------------------------------------------------- settings
W, H = 1280, 720
FPS = 60
ARENA = pygame.Rect(40, 90, W - 80, H - 130)
WIN_ROUNDS = 3
SHIP_R = 18
BULLET_SPEED = 760
BULLET_DAMAGE = 12

BG = (6, 6, 18)
WHITE = (255, 255, 255)
P1_COLOR = (0, 230, 255)
P2_COLOR = (255, 50, 170)
POWER_COLORS = {"rapid": (255, 220, 0), "triple": (120, 255, 90),
                "shield": (90, 140, 255), "heal": (255, 90, 90)}
POWER_LETTER = {"rapid": "R", "triple": "3", "shield": "S", "heal": "+"}


def scale(color, f):
    return tuple(max(0, min(255, int(c * f))) for c in color)


_glow_cache = {}


def blit_glow(surf, pos, radius, color):
    """Additive soft glow - drawn onto the light layer."""
    key = (radius, color)
    if key not in _glow_cache:
        g = pygame.Surface((radius * 2, radius * 2))
        for r in range(radius, 0, -1):
            g_col = scale(color, (1 - r / radius) ** 1.8)
            pygame.draw.circle(g, g_col, (radius, radius), r)
        _glow_cache[key] = g
    surf.blit(_glow_cache[key], (pos[0] - radius, pos[1] - radius),
              special_flags=pygame.BLEND_ADD)


class NoKeys:
    def __getitem__(self, k):
        return False


# ---------------------------------------------------------------- sound
class Sfx:
    """Retro sounds synthesized in code - no audio files needed."""

    def __init__(self):
        self.ok = False
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(44100, -16, 2, 512)
            self.rate, _, self.ch = pygame.mixer.get_init()
            self.sounds = {
                "shoot": self.make(self.tone(0.10, 900, 250, True, 0.12)),
                "hit": self.make(self.noise(0.12, 0.35)),
                "boom": self.make(self.noise(0.8, 0.7, low=True)),
                "pickup": self.make(self.tone(0.25, 400, 1300, False, 0.25)),
                "shield": self.make(self.tone(0.08, 1600, 1400, False, 0.15)),
                "beep": self.make(self.tone(0.15, 660, 660, True, 0.10)),
                "go": self.make(self.tone(0.35, 990, 990, True, 0.12)),
            }
            self.ok = True
        except Exception:
            pass  # game still works without sound

    def tone(self, dur, f0, f1, square, vol):
        n, out, ph = int(self.rate * dur), [], 0.0
        for i in range(n):
            t = i / n
            ph += 2 * math.pi * (f0 + (f1 - f0) * t) / self.rate
            v = math.sin(ph)
            if square:
                v = 1.0 if v > 0 else -1.0
            out.append(v * vol * (1 - t))
        return out

    def noise(self, dur, vol, low=False):
        n, out, last = int(self.rate * dur), [], 0.0
        for i in range(n):
            t = i / n
            r = random.uniform(-1, 1)
            if low:
                last = last * 0.92 + r * 0.08
                r = last * 4
            out.append(r * vol * (1 - t) ** 2)
        return out

    def make(self, samples):
        arr = array("h")
        for s in samples:
            v = int(max(-1.0, min(1.0, s)) * 32767)
            arr.extend([v] * self.ch)
        return pygame.mixer.Sound(buffer=arr.tobytes())

    def play(self, name):
        if self.ok:
            self.sounds[name].play()


# ---------------------------------------------------------------- objects
class Particle:
    __slots__ = ("pos", "vel", "life", "max", "color", "size", "drag")

    def __init__(self, pos, vel, life, color, size, drag=0.92):
        self.pos, self.vel = pygame.Vector2(pos), pygame.Vector2(vel)
        self.life = self.max = life
        self.color, self.size, self.drag = color, size, drag

    def update(self, dt):
        self.pos += self.vel * dt
        self.vel *= self.drag ** (dt * 60)
        self.life -= dt

    def draw(self, light):
        f = max(0.0, self.life / self.max)
        pygame.draw.circle(light, scale(self.color, f), self.pos, max(1, self.size * f))


class Ring:
    def __init__(self, pos, color, speed=500, life=0.5):
        self.pos, self.color, self.speed = pygame.Vector2(pos), color, speed
        self.life = self.max = life

    def draw(self, light):
        f = max(0.0, self.life / self.max)
        r = (1 - f) * self.speed * self.max + 4
        pygame.draw.circle(light, scale(self.color, f), self.pos, r, max(1, int(6 * f)))


class Bullet:
    def __init__(self, pos, vel, owner):
        self.pos, self.vel, self.owner = pygame.Vector2(pos), pygame.Vector2(vel), owner
        self.color = owner.color
        self.life, self.bounces, self.armed = 2.4, 2, False
        self.trail = []

    def update(self, dt, obstacles):
        self.trail.append(pygame.Vector2(self.pos))
        self.trail = self.trail[-8:]
        prev = pygame.Vector2(self.pos)
        self.pos += self.vel * dt
        self.life -= dt
        bounced = False
        if not ARENA.left < self.pos.x < ARENA.right:
            self.vel.x *= -1
            self.pos.x = prev.x
            bounced = True
        if not ARENA.top < self.pos.y < ARENA.bottom:
            self.vel.y *= -1
            self.pos.y = prev.y
            bounced = True
        for r in obstacles:
            if r.collidepoint(self.pos):
                if prev.x < r.left or prev.x > r.right:
                    self.vel.x *= -1
                else:
                    self.vel.y *= -1
                self.pos = prev
                bounced = True
                break
        if bounced:
            self.bounces -= 1
            self.armed = False  # ricochets can hit their owner!
            if self.bounces < 0:
                self.life = 0
        return bounced

    def draw(self, world, light):
        n = len(self.trail)
        for i in range(1, n):
            pygame.draw.line(light, scale(self.color, i / n), self.trail[i - 1],
                             self.trail[i], max(1, int(5 * i / n)))
        blit_glow(light, self.pos, 18, self.color)
        blit_glow(light, self.pos, 10, (255, 140, 40))  # fireball core
        pygame.draw.circle(world, (255, 240, 190), self.pos, 3)


class PowerUp:
    def __init__(self, pos, kind):
        self.pos, self.kind = pygame.Vector2(pos), kind
        self.color = POWER_COLORS[kind]
        self.t, self.life = random.random() * 6, 12.0

    def draw(self, world, light, font):
        if self.life < 2.5 and int(self.life * 8) % 2 == 0:
            return  # blink before vanishing
        y = self.pos.y + math.sin(self.t * 3) * 4
        a = self.t * 2
        pts = [(self.pos.x + math.cos(a + i * math.pi / 2) * 16,
                y + math.sin(a + i * math.pi / 2) * 16) for i in range(4)]
        blit_glow(light, (self.pos.x, y), 34, scale(self.color, 0.7))
        pygame.draw.polygon(world, scale(self.color, 0.25), pts)
        pygame.draw.polygon(light, self.color, pts, 3)
        txt = font.render(POWER_LETTER[self.kind], True, WHITE)
        world.blit(txt, txt.get_rect(center=(self.pos.x, y)))


class Ship:
    def __init__(self, x, y, angle, color, controls, name):
        self.spawn = (x, y, angle)
        self.color, self.controls, self.name = color, controls, name
        self.reset()

    def reset(self):
        x, y, a = self.spawn
        self.pos, self.vel, self.angle = pygame.Vector2(x, y), pygame.Vector2(), a
        self.hp, self.cool = 100, 0.0
        self.rapid = self.triple = self.shield = self.flash = 0.0
        self.alive, self.thrusting = True, False
        self.flap_t, self.phase = random.uniform(0, 6), random.uniform(0, 6)

    def forward(self):
        r = math.radians(self.angle)
        return pygame.Vector2(math.cos(r), math.sin(r))

    def update(self, dt, keys, game):
        if not self.alive:
            return
        c = self.controls
        self.thrusting = keys[c["up"]]
        if keys[c["left"]]:
            self.angle -= 120 * dt     #how reactive rotation is  was 230
            self.thrusting=True
        if keys[c["right"]]:
            self.angle += 120 * dt   #how reactive rotation is  was 230
            self.thrusting=True
        f = self.forward()
   
        if self.thrusting:
            self.vel += f * 560 * dt
            for _ in range(2):
                d = (-f).rotate(random.uniform(-18, 18))
                col = random.choice([self.color, (255, 170, 60), (255, 230, 150)])
                game.particles.append(Particle(self.pos - f * 12, d * random.uniform(140, 260)
                                               + self.vel * 0.4, 0.35, col, 4))
        if keys[c["down"]]:
            self.vel -= f * 280 * dt
        self.vel *= 0.985 ** (dt * 60)
        if self.vel.length() > 200:         #MAX SPEED
            self.vel.scale_to_length(200)
        self.pos += self.vel * dt

        # arena walls
        if self.pos.x - SHIP_R < ARENA.left or self.pos.x + SHIP_R > ARENA.right:
            self.pos.x = max(ARENA.left + SHIP_R, min(ARENA.right - SHIP_R, self.pos.x))
            self.vel.x *= -0.6
        if self.pos.y - SHIP_R < ARENA.top or self.pos.y + SHIP_R > ARENA.bottom:
            self.pos.y = max(ARENA.top + SHIP_R, min(ARENA.bottom - SHIP_R, self.pos.y))
            self.vel.y *= -0.6
        # obstacles
        for r in game.obstacles:
            closest = pygame.Vector2(max(r.left, min(self.pos.x, r.right)),
                                     max(r.top, min(self.pos.y, r.bottom)))
            d = self.pos - closest
            if d.length() < SHIP_R:
                if d.length() == 0:
                    self.pos -= self.vel * dt * 2
                    self.vel *= -0.5
                else:
                    n = d.normalize()
                    self.pos = closest + n * SHIP_R
                    if self.vel.dot(n) < 0:
                        self.vel = self.vel.reflect(n) * 0.6

        self.flap_t += dt * (16 if self.thrusting else 6)
        for attr in ("cool", "rapid", "triple", "shield", "flash"):
            setattr(self, attr, max(0.0, getattr(self, attr) - dt))
        if any(keys[k] for k in c["fire"]) and self.cool <= 0:
            game.fire(self)

    def local(self, x, y):
        """Convert dragon-space coords (x = forward, y = sideways) to screen coords."""
        f = self.forward()
        return self.pos + f * x + pygame.Vector2(-f.y, f.x) * y

    def draw(self, world, light, t):
        if not self.alive:
            return
        L = self.local
        col = WHITE if self.flash > 0 else self.color
        dark = scale(self.color, 0.22)
        blit_glow(light, self.pos, 64, scale(self.color, 0.18))

        # tail - swishes side to side
        tail = [L(-10 - i * 5, math.sin(t * 5 + self.phase - i * 0.6) * i * 0.9) for i in range(9)]
        for i in range(1, len(tail)):
            pygame.draw.line(light, col, tail[i - 1], tail[i], max(2, 7 - i))
        d = tail[-1] - tail[-2]
        d = d.normalize() if d.length() else -self.forward()
        s = pygame.Vector2(-d.y, d.x)
        end = tail[-1]
        spade = [end + d * 9, end + s * 5, end - d * 2, end - s * 5]
        pygame.draw.polygon(world, dark, spade)
        pygame.draw.polygon(light, col, spade, 2)

        # wings - flap faster while flying forward
        flap = math.sin(self.flap_t)
        for sg in (1, -1):
            span = 25 + 7 * flap
            wing = [L(6, 5 * sg), L(-1, (span + 4) * sg), L(-7, (span - 3) * sg),
                    L(-12, (span + 1) * sg), L(-16, (span - 9) * sg), L(-10, 6 * sg)]
            pygame.draw.polygon(world, dark, wing)
            pygame.draw.polygon(light, scale(col, 0.85), wing, 2)
            for tip in (wing[1], wing[3]):  # wing bones
                pygame.draw.line(light, scale(col, 0.5), wing[0], tip, 1)

        # body + back spikes
        body = [L(16, 0), L(8, 7), L(-6, 7), L(-14, 0), L(-6, -7), L(8, -7)]
        pygame.draw.polygon(world, dark, body)
        pygame.draw.polygon(light, col, body, 3)
        for x in (7, 0, -7):
            pygame.draw.circle(light, col, L(x, 0), 2)

        # head, horns, glowing eyes
        head = [L(14, -5), L(24, -5), L(32, -2), L(32, 2), L(24, 5), L(14, 5)]
        pygame.draw.polygon(world, dark, head)
        pygame.draw.polygon(light, col, head, 2)
        for sg in (1, -1):
            pygame.draw.line(light, col, L(18, 4 * sg), L(9, 11 * sg), 2)
            pygame.draw.circle(light, (255, 240, 120), L(25, 3 * sg), 2)
        if self.cool > 0.05:  # embers at the mouth right after breathing fire
            blit_glow(light, L(34, 0), 12, (255, 130, 30))

        if self.shield > 0:
            pulse = 0.6 + 0.4 * math.sin(t * 12)
            if self.shield > 1.5 or int(t * 10) % 2:
                pygame.draw.circle(light, scale(POWER_COLORS["shield"], pulse), self.pos, 42, 3)


# ---------------------------------------------------------------- game
class Game:
    def __init__(self, screen):
        self.screen = screen
        self.world = pygame.Surface((W, H))
        self.light = pygame.Surface((W, H))
        mono = "consolas,menlo,dejavusansmono,couriernew,monospace"
        self.font_big = pygame.font.SysFont(mono, 92, bold=True)
        self.font_mid = pygame.font.SysFont(mono, 40, bold=True)
        self.font_small = pygame.font.SysFont(mono, 20, bold=True)
        self.sfx = Sfx()

        cx, cy = ARENA.center
        pillar = pygame.Rect(0, 0, 40, 200)
        pillar.center = (cx, cy)
        self.obstacles = [pillar]
        for dx in (-1, 1):
            for dy in (-1, 1):
                r = pygame.Rect(0, 0, 150, 28)
                r.center = (cx + dx * 300, cy + dy * 165)
                self.obstacles.append(r)

        self.stars = [(random.uniform(0, W), random.uniform(0, H), random.uniform(0.6, 2.0),
                       random.uniform(0, 6.3)) for _ in range(170)]
        p2_keys = dict(up=pygame.K_r, down=pygame.K_f, left=pygame.K_d, right=pygame.K_g,
                       fire=(pygame.K_i, pygame.K_w))
        p1_keys = dict(up=pygame.K_UP, down=pygame.K_DOWN, left=pygame.K_LEFT,
                       right=pygame.K_RIGHT,
                       fire=(pygame.K_z, pygame.K_x, pygame.K_LSHIFT))
        self.ships = [Ship(ARENA.left + 110, cy, 0, P1_COLOR, p1_keys, "PLAYER 1"),
                      Ship(ARENA.right - 110, cy, 180, P2_COLOR, p2_keys, "PLAYER 2")]
        self.score = [0, 0]
        self.state, self.timer, self.time, self.shake = "title", 0.0, 0.0, 0.0
        self.round_winner = None
        self.new_round()
            
    # ---------- flow
    def new_round(self):
        for s in self.ships:
            s.reset()
        self.bullets, self.particles, self.rings = [], [], []
        self.powerups, self.texts = [], []
        self.power_timer = random.uniform(4, 6)

    def start_countdown(self):
        self.new_round()
        self.state, self.timer, self.last_beep = "countdown", 3.0, 4

    # ---------- actions
    def fire(self, ship):
        f = ship.forward()
        for a in ([-12, 0, 12] if ship.triple > 0 else [0]):
            d = f.rotate(a)
            self.bullets.append(Bullet(ship.pos + d * 34, d * BULLET_SPEED + ship.vel * 0.3, ship))
        ship.cool = 0.1 if ship.rapid > 0 else 0.26
        ship.vel -= f * 2  # recoil
        for _ in range(6):
            d = f.rotate(random.uniform(-35, 35))
            self.particles.append(Particle(ship.pos + f * 34, d * random.uniform(100, 300), 0.25,
                                           random.choice([(255, 220, 120), (255, 120, 30)]), 4))
        self.shake = max(self.shake, 2)
        self.sfx.play("shoot")

    def sparks(self, pos, color, n, speed=320, size=4, life=0.5):
        for _ in range(n):
            v = pygame.Vector2(random.uniform(0.2, 1) * speed, 0).rotate(random.uniform(0, 360))
            self.particles.append(Particle(pos, v, random.uniform(0.5, 1) * life, color, size))

    def explode(self, ship):
        ship.alive = False
        for col in (ship.color, WHITE, (255, 170, 60)):
            self.sparks(ship.pos, col, 45, 650, 6, 1.3)
        self.rings += [Ring(ship.pos, ship.color, 700, 0.6), Ring(ship.pos, WHITE, 400, 0.4)]
        self.shake = 22
        self.sfx.play("boom")

    def float_text(self, text, pos, color):
        self.texts.append([text, pygame.Vector2(pos), 1.2, color])

    def spawn_powerup(self):
        for _ in range(40):
            p = pygame.Vector2(random.uniform(ARENA.left + 50, ARENA.right - 50),           
                               random.uniform(ARENA.top + 50, ARENA.bottom - 50))
            if any(r.inflate(70, 70).collidepoint(p) for r in self.obstacles):
                continue
            if any(p.distance_to(s.pos) < 140 for s in self.ships):
                continue
            self.powerups.append(PowerUp(p, random.choice(list(POWER_COLORS))))
            return

    # ---------- update
    def step(self, dt, keys, events):
        self.time += dt
        for e in events:
            if e.type == pygame.KEYDOWN and e.key in (pygame.K_5, pygame.K_6):
                if self.state == "title":
                    self.start_countdown()
                elif self.state == "match_over" and self.timer <= 0:
                    self.score = [0, 0]
                    self.start_countdown()

        if self.state == "title":
            return
        if self.state == "round_over" and self.timer > 1.6:
            dt *= 0.35  # slow-motion kill cam

        if self.state == "countdown":
            self.timer -= dt
            if math.ceil(self.timer) < self.last_beep and self.timer > 0:
                self.last_beep = math.ceil(self.timer)
                self.sfx.play("beep")
            if self.timer <= 0:
                self.state = "play"
                self.sfx.play("go")
        elif self.state in ("round_over", "match_over"):
            self.timer -= dt
            if self.state == "round_over" and self.timer <= 0:
                if max(self.score) >= WIN_ROUNDS:
                    self.state, self.timer = "match_over", 1.0
                else:
                    self.start_countdown()

        controls = keys if self.state == "play" else NoKeys()
        for s in self.ships:
            s.update(dt, controls, self)

        # ship vs ship bump
        a, b = self.ships
        if a.alive and b.alive and a.pos.distance_to(b.pos) < SHIP_R * 2:
            n = (a.pos - b.pos)
            n = n.normalize() if n.length() else pygame.Vector2(1, 0)
            a.vel, b.vel = a.vel + n * 200, b.vel - n * 200
            a.pos += n * 3
            b.pos -= n * 3

        # bullets
        for bl in self.bullets:
            if bl.update(dt, self.obstacles):
                self.sparks(bl.pos, bl.color, 5, 200, 3, 0.25)
            for s in self.ships:
                if bl.life <= 0 or not s.alive or (s is bl.owner and not bl.armed):
                    continue
                if bl.pos.distance_to(s.pos) < SHIP_R + 4:
                    bl.life = 0
                    if self.state != "play":
                        continue
                    if s.shield > 0:
                        self.sparks(bl.pos, POWER_COLORS["shield"], 12, 300, 3, 0.4)
                        self.sfx.play("shield")
                        continue
                    s.hp -= BULLET_DAMAGE
                    s.flash = 0.12
                    s.vel += bl.vel.normalize() * 130
                    self.sparks(bl.pos, s.color, 18, 380, 4, 0.5)
                    self.sparks(bl.pos, WHITE, 6, 250, 3, 0.3)
                    self.shake = max(self.shake, 7)
                    self.sfx.play("hit")
                    if s.hp <= 0:
                        self.explode(s)
                        w = 1 - self.ships.index(s)
                        self.score[w] += 1
                        self.round_winner = w
                        self.state, self.timer = "round_over", 2.8
        self.bullets = [bl for bl in self.bullets if bl.life > 0]

        # power-ups
        if self.state == "play":
            self.power_timer -= dt
            if self.power_timer <= 0 and len(self.powerups) < 2:
                self.spawn_powerup()
                self.power_timer = random.uniform(6, 9)
        for p in self.powerups:
            p.t += dt
            p.life -= dt
            for s in self.ships:
                if s.alive and p.life > 0 and s.pos.distance_to(p.pos) < SHIP_R + 18:
                    p.life = 0
                    if p.kind == "heal":
                        s.hp = min(100, s.hp + 35)
                    else:
                        setattr(s, p.kind, 6.0 if p.kind != "shield" else 5.0)
                    names = {"rapid": "RAPID FIRE", "triple": "TRIPLE SHOT",
                             "shield": "SHIELD", "heal": "+35 HP"}
                    self.float_text(names[p.kind], p.pos, p.color)
                    self.rings.append(Ring(p.pos, p.color, 300, 0.4))
                    self.sparks(p.pos, p.color, 20, 250, 4, 0.6)
                    self.sfx.play("pickup")
        self.powerups = [p for p in self.powerups if p.life > 0]

        for p in self.particles:
            p.update(dt)
        self.particles = [p for p in self.particles if p.life > 0][-1500:]
        for r in self.rings:
            r.life -= dt
        self.rings = [r for r in self.rings if r.life > 0]
        for t in self.texts:
            t[1].y -= 40 * dt
            t[2] -= dt
        self.texts = [t for t in self.texts if t[2] > 0]
        self.shake = max(0.0, self.shake - 40 * dt)

    # ---------- draw
    def text(self, surf, msg, font, color, center, glow=True):
        img = font.render(msg, True, color)
        rect = img.get_rect(center=center)
        if glow:
            g = font.render(msg, True, scale(color, 0.8))
            small = pygame.transform.smoothscale(g, (max(1, rect.w // 5), max(1, rect.h // 5)))
            big = pygame.transform.smoothscale(small, (rect.w + 40, rect.h + 30))
            surf.blit(big, big.get_rect(center=center), special_flags=pygame.BLEND_ADD)
        surf.blit(img, rect)

    def draw(self):
        world, light, t = self.world, self.light, self.time
        world.fill(BG)
        light.fill((0, 0, 0))

        for x, y, sz, ph in self.stars:
            b = 90 + 80 * math.sin(t * 1.5 * sz + ph)
            pygame.draw.circle(world, (b, b, min(255, b + 40)), (x, y), sz)

        for gx in range(ARENA.left, ARENA.right, 40):
            pygame.draw.line(world, (16, 16, 40), (gx, ARENA.top), (gx, ARENA.bottom))
        for gy in range(ARENA.top, ARENA.bottom, 40):
            pygame.draw.line(world, (16, 16, 40), (ARENA.left, gy), (ARENA.right, gy))
        pulse = 0.75 + 0.25 * math.sin(t * 2)
        pygame.draw.rect(light, scale((90, 70, 255), pulse), ARENA, 3, border_radius=6)

        for r in self.obstacles:
            pygame.draw.rect(world, (22, 18, 50), r, border_radius=4)
            pygame.draw.rect(light, scale((170, 90, 255), pulse), r, 3, border_radius=4)

        for p in self.powerups:
            p.draw(world, light, self.font_small)
        for bl in self.bullets:
            bl.draw(world, light)
        for s in self.ships:
            s.draw(world, light, t)
        for p in self.particles:
            p.draw(light)
        for r in self.rings:
            r.draw(light)

        # bloom: blur the light layer and add it on top twice
        small = pygame.transform.smoothscale(light, (W // 8, H // 8))
        bloom = pygame.transform.smoothscale(small, (W, H))
        world.blit(light, (0, 0), special_flags=pygame.BLEND_ADD)
        world.blit(bloom, (0, 0), special_flags=pygame.BLEND_ADD)
        world.blit(bloom, (0, 0), special_flags=pygame.BLEND_ADD)

        for msg, pos, life, col in self.texts:
            self.text(world, msg, self.font_small, scale(col, min(1, life * 2)), pos, False)

        off = (random.uniform(-self.shake, self.shake), random.uniform(-self.shake, self.shake))
        self.screen.fill((0, 0, 0))
        self.screen.blit(world, off)
        self.draw_hud()

    def draw_hud(self):
        sc = self.screen
        for i, s in enumerate(self.ships):
            x = 40 if i == 0 else W - 40 - 420
            label = self.font_small.render(s.name, True, s.color)
            sc.blit(label, (x if i == 0 else x + 420 - label.get_width(), 18))
            bar = pygame.Rect(x, 46, 420, 18)
            pygame.draw.rect(sc, (30, 30, 50), bar, border_radius=9)
            fill = bar.copy()
            fill.w = int(420 * max(0, s.hp) / 100)
            if i == 1:
                fill.right = bar.right
            hp_col = s.color if s.hp > 30 or int(self.time * 6) % 2 else WHITE
            if fill.w > 0:
                pygame.draw.rect(sc, hp_col, fill, border_radius=9)
            pygame.draw.rect(sc, scale(s.color, 0.6), bar, 2, border_radius=9)
            for k in range(WIN_ROUNDS):  # round pips
                px = (x + 260 + k * 24) if i == 0 else (x + 160 - k * 24)
                pygame.draw.circle(sc, s.color, (px, 28), 8, 0 if k < self.score[i] else 2)
            buffs = [f"{n} {getattr(s, a):.0f}s" for a, n in
                     (("rapid", "RAPID"), ("triple", "TRIPLE"), ("shield", "SHIELD"))
                     if getattr(s, a) > 0]
            if buffs:
                b = self.font_small.render("  ".join(buffs), True, WHITE)
                sc.blit(b, (x if i == 0 else x + 420 - b.get_width(), 68))

        cx, cy = W // 2, H // 2
        if self.state == "title":
            veil = pygame.Surface((W, H), pygame.SRCALPHA)
            veil.fill((0, 0, 20, 170))
            sc.blit(veil, (0, 0))
            self.text(sc, "DRAGON DUEL", self.font_big, P1_COLOR, (cx - 3, cy - 120))
            self.text(sc, "DRAGON DUEL", self.font_big, P2_COLOR, (cx + 3, cy - 116), False)
            lines = [("P1:  W A S D  move   SPACE / F  fire", P1_COLOR),
                     ("P2:  ARROWS  move   ENTER / R-CTRL  fire", P2_COLOR),
                     ("First to 3 wins.", WHITE)]
            for k, (ln, col) in enumerate(lines):
                self.text(sc, ln, self.font_small, col, (cx, cy + k * 34), False)
            if int(self.time * 2) % 2 == 0:
                self.text(sc, "PRESS START TO START", self.font_mid, WHITE, (cx, cy + 160))
        elif self.state == "countdown":
            n = math.ceil(self.timer)
            grow = 1 + (n - self.timer) * 0.6
            img = self.font_big.render(str(n), True, WHITE)
            img = pygame.transform.smoothscale(img, (int(img.get_width() * grow),
                                                     int(img.get_height() * grow)))
            sc.blit(img, img.get_rect(center=(cx, cy)))
        elif self.state == "round_over":
            w = self.ships[self.round_winner]
            self.text(sc, f"{w.name} SCORES!", self.font_mid, w.color, (cx, cy - 20))
            self.text(sc, f"{self.score[0]}  -  {self.score[1]}", self.font_mid, WHITE, (cx, cy + 40))
        elif self.state == "match_over":
            w = self.ships[self.round_winner]
            veil = pygame.Surface((W, H), pygame.SRCALPHA)
            veil.fill((0, 0, 20, 140))
            sc.blit(veil, (0, 0))
            self.text(sc, f"{w.name} WINS!", self.font_big, w.color, (cx, cy - 40))
            if self.timer <= 0 and int(self.time * 2) % 2 == 0:
                self.text(sc, "PRESS START FOR A REMATCH", self.font_mid, WHITE,
                          (cx, cy + 70))


# ---------------------------------------------------------------- main
def main():
    pygame.mixer.pre_init(44100, -16, 2, 512)
    pygame.init()
    screen = pygame.display.set_mode((W, H), pygame.SCALED)
    pygame.event.set_grab(True)
    pygame.display.set_caption("DRAGON DUEL")
    clock = pygame.time.Clock()
    game = Game(screen)
    pygame.display.toggle_fullscreen()
    while True:
        dt = min(clock.tick(FPS) / 1000.0, 1 / 30)
        events = pygame.event.get()
        for e in events:
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_e):
                pygame.quit()
                sys.exit()
            if e.type == pygame.KEYDOWN and e.key == pygame.K_F11:
                pygame.display.toggle_fullscreen()
        game.step(dt, pygame.key.get_pressed(), events)
        game.draw()
        pygame.display.flip()


if __name__ == "__main__":
    main()
