"""Matt Parker's 2021 tree animations (CSV, 500 LEDs, MIT) as movies for our 400-LED cone.

Usage: python3 -m treelab.gallery.import_matt_parker_2021 <xmastree2021 checkout> --layout layout.json --out DIR
Both trees are normalised to height 0..1 and floor radius -1..1; each of our LEDs takes the color of the nearest
LED of his tree. His sequences run at 30 fps; ours at 15, neighbouring frames are blended, not dropped.
Flags and Bad Apple are left out: flat pictures and video turn to mush on a cone of 400 LEDs.
"""
import csv
import math
import os


from treelab.engine.frame_edits import frames_from_rate
from treelab.gallery.gallery_common import cap_length, gallery_arguments, write_index, write_movie_file
from treelab.tree_kit import normalized_heights

SOURCE_FPS = 30
GROUP = "Matt Parker 2021"
ANIMATIONS = (
    ("bouncy-ball", "Прыгающий мяч", "MP Ball", "Мяч скачет внутри ёлки, отскакивая от стенок"),
    ("equalizer", "Эквалайзер", "MP Equalizer", "Столбики эквалайзера по кругу ёлки"),
    ("explosion", "Взрыв", "MP Explosion", "Вспышка в центре и расходящаяся ударная волна"),
    ("explosions-v2-9_7", "Салют", "MP Fireworks", "Серия разноцветных взрывов в разных местах"),
    ("lerp", "Переливы", "MP Lerp", "Плавные переходы цветов по всей ёлке"),
    ("particle_accelerator", "Ускоритель частиц", "MP Accelerator", "Частицы разгоняются по кольцам"),
    ("pulsing_heart", "Сердце", "MP Heart", "Пульсирующее сердце"),
    ("quantum-rainbow", "Квантовая радуга", "MP Quantum", "Радуга, мерцающая квантами"),
    ("rainbow-corkscrew", "Радужный штопор", "MP Corkscrew", "Радужная спираль (на конусе может рябить)"),
    ("rainbow-explosion", "Радужный взрыв", "MP Rbw Boom", "Радужная сфера расширяется из центра"),
    ("rainbow-implosion", "Радужное схлопывание", "MP Rbw Implode", "Радужная сфера сжимается к центру"),
    ("rainbow-ripple", "Радужная рябь", "MP Rbw Ripple", "Радужные круги бегут по ёлке"),
    ("rainbow-spin", "Радужная карусель", "MP Rbw Spin", "Радуга вращается вокруг ствола"),
    ("rainbow_sine", "Радужная синусоида", "MP Rbw Sine", "Радужная волна по высоте"),
    ("santa_hat_effect", "Колпак Санты", "MP Santa Hat", "Красно-белый колпак на ёлке"),
    ("twinkles", "Мерцание", "MP Twinkles", "Разноцветные огоньки вспыхивают и гаснут"),
    ("morse-xmas-twinkle", "Морзянка", "MP Morse", "Merry Xmas азбукой Морзе, с мерцанием"),
    ("running_pi", "Бегущее π", "MP Pi", "Цифры числа π бегут цветами"),
)


def normalized(points, height_axis):
    """(x, height, z) with height 0..1 by percentiles and the floor plane scaled to radius 1."""
    if height_axis == 1:
        heights = normalized_heights(points)
        floor = [(x, z) for x, _, z in points]
    else:
        tops = sorted(point[2] for point in points)
        low, high = tops[int(len(tops) * 0.02)], tops[int(len(tops) * 0.98) - 1]
        heights = [min(1.0, max(0.0, (point[2] - low) / (high - low))) for point in points]
        floor = [(x, y) for x, y, _ in points]
    radius = max(math.hypot(x, z) for x, z in floor) or 1.0
    return [(x / radius, height, z / radius) for (x, z), height in zip(floor, heights)]


def nearest_map(ours, theirs):
    return [min(range(len(theirs)), key=lambda index: sum((a - b) ** 2 for a, b in zip(point, theirs[index])))
            for point in ours]


def read_frames(path, mapping):
    frames = []
    with open(path, encoding="utf-8-sig") as csv_file:
        reader = csv.reader(csv_file)
        next(reader)
        for row in reader:
            values = row[1:]
            frame = bytearray()
            for source in mapping:
                frame += bytes(min(255, max(0, int(float(values[source * 3 + channel])))) for channel in range(3))
            frames.append(bytes(frame))
    return frames


def main():
    args, points = gallery_arguments(__doc__.splitlines()[0], "a checkout of github.com/standupmaths/xmastree2021")
    ours = normalized(points, height_axis=1)
    with open(os.path.join(args.source, "coords_2021.csv"), encoding="utf-8-sig") as coords_file:
        theirs = normalized([tuple(float(value) for value in row) for row in csv.reader(coords_file) if row], height_axis=2)
    mapping = nearest_map(ours, theirs)
    entries = []
    for name, title, movie_name, description in ANIMATIONS:
        frames = frames_from_rate(read_frames(os.path.join(args.source, "examples", f"{name}.csv"), mapping), SOURCE_FPS)
        frames = cap_length(frames)
        effect_id = "mp21_" + name.replace("-", "_").split("_9")[0]
        entries.append({"id": effect_id, "movie_name": movie_name, "title": title,
                        "description": f"{description}. Matt Parker, xmastree2021 (MIT)", "group": GROUP,
                        "file": write_movie_file(args.out, effect_id, frames)})
        print(f"{effect_id}: {len(frames)} frames, {len(frames) / 15:.0f} s", flush=True)
    write_index(args.out, entries)


if __name__ == "__main__":
    main()
