"""xled_plus effects (Anders Holst's 2021 advent calendar and others, MIT) rendered offline on our 3D layout.

Usage: python3 -m treelab.gallery.render_xled_plus <xled_plus checkout> --layout layout.json --out DIR
Each sample script runs as is, but against an offline controller: it gets our LED layout and string config instead
of a tree, and its launch is intercepted to collect frames, so the real tree is never touched. Movies are moved to
15 fps; realtime-only effects are recorded for RT_SECONDS and their ends crossfaded into a loop. Day 6 and Day 8
open with a whole-tree flash and are left out.
"""
import io
import os
import runpy
import sys
import tempfile


from treelab.engine.frame_edits import close_loop, frames_from_rate, split_frames
from treelab.gallery.gallery_common import cap_length, gallery_arguments, write_index, write_movie_file

GROUP = "xled_plus"
RT_SECONDS = 45
XLED_STUB = {
    "__init__.py": "",
    "control.py": "class ControlInterface:\n    def __init__(self, host, hw_address=None):\n"
                  "        self.host, self.hw_address = host, hw_address\n",
    "util.py": "def date_from_seconds_after_midnight(value):\n    return value\n"
               "def seconds_after_midnight(value=None):\n    return 0\n",
    "security.py": "def sha1sum(data):\n    return b''\n",
    "exceptions.py": "class HighInterfaceError(Exception):\n    pass\nclass DiscoverTimeout(Exception):\n    pass\n",
    "discover.py": "def discover(*args, **kwargs):\n    raise RuntimeError('offline')\n"
                   "def xdiscover(*args, **kwargs):\n    raise RuntimeError('offline')\n",
}
SAMPLES = (
    ("day1", "Мерцающие звёзды", "XL Stars", "Звёзды тихо мерцают на тёмной ёлке"),
    ("day2", "Вода", "XL Water", "Голубые, зелёные и белые блики, как вода в пруду"),
    ("day3", "Золото", "XL Gold", "Яркие золотые искры"),
    ("day4", "Светлый градиент", "XL White Grad", "Медленный градиент между двумя светлыми дополнительными цветами"),
    ("day5", "От тёмного к светлому", "XL Dark Light", "Градиент от тёмного к светлому, оттенок медленно меняется"),
    ("day7", "Дыхание цветов", "XL Breathing", "Подобранные цвета плавно дышат"),
    ("day9", "Пульсация зелёного", "XL Pulse Green", "Огоньки зелёной гаммы плавно пульсируют"),
    ("day10", "Пульсация розового", "XL Pulse Pink", "Огоньки розовой гаммы плавно пульсируют"),
    ("day11", "Жёлтые градиенты", "XL Yellow Grad", "Жёлто-зелёно-оранжевые градиенты идут по диагонали"),
    ("day12", "Синие градиенты", "XL Blue Grad", "Сине-зелёно-фиолетовые градиенты в разных направлениях"),
    ("day13", "Огонь", "XL Fire", "Ёлка в огне"),
    ("day14", "Петли: красный, пурпурный, зелёный", "XL Loops RMG", "Каждый огонёк бежит по своему циклу цветов"),
    ("day15", "Петли: синий, фиолетовый, оранжевый", "XL Loops BPO", "Каждый огонёк бежит по своему циклу цветов"),
    ("day16", "Колесо белых", "XL White Wheel", "Тёплые и холодные белые по кругу"),
    ("day17", "Закат", "XL Sunset", "Закатные краски"),
    ("day18", "Движущиеся фигуры", "XL Shapes", "Цветные геометрические фигуры плывут по ёлке"),
    ("day19", "Вращающаяся звезда", "XL Star", "Звезда вращается на переливающемся фоне"),
    ("day20", "Калейдоскоп", "XL Kaleido", "Медленно меняющийся симметричный узор"),
    ("day21", "Луна", "XL Moon", "Самая длинная ночь года и луна"),
    ("day22", "Снежинки", "XL Snowflakes", "Снежинки падают на фиолетово-синем фоне"),
    ("day23", "Кристалл", "XL Crystal", "Белый кристалл переливается всеми цветами"),
    ("day24", "Ёлочные шары", "XL Balls", "Цветные шары плывут на искрящемся белом фоне"),
    ("day25", "Блуждание цвета", "XL Walk", "Сплошной цвет медленно и случайно меняется"),
    ("day26", "Дополнительные цвета", "XL Complement", "Градиент между случайным цветом и его дополнительным"),
    ("day27", "Бесконечный калейдоскоп", "XL Kaleido Inf", "Калейдоскоп без повторов"),
    ("day28", "Цветы", "XL Flowers", "Разноцветные цветы распускаются из центра"),
    ("day29", "Прыгающие мячи", "XL Bouncing", "Мячи медленно меняют цвет и прыгают"),
    ("day30", "Блуждание с градиентом", "XL Walk Grad", "Блуждание цвета со случайным направлением градиента"),
    ("day31a", "Салют A", "XL Fireworks A", "Цветные облака растут и искрятся"),
    ("day31b", "Салют B", "XL Fireworks B", "Цветные облака растут и искрятся, вариант B"),
    ("candycane", "Леденец", "XL Candy Cane", "Узор новогоднего леденца"),
    ("colmeander", "Блуждающие цвета", "XL Meander", "Цвета медленно блуждают по ёлке"),
    ("slow_rainbow", "Медленная радуга", "XL Rainbow", "Радуга медленно дрейфует, оборот за 2 минуты"),
    ("spectrum", "Спектр", "XL Spectrum", "Весь спектр по ёлке"),
    ("spectrumlight", "Светлый спектр", "XL Spectrum Lt", "Светлый спектр по ёлке"),
)


class Captured(Exception):
    def __init__(self, effect=None, movie=None, fps=None, realtime=False):
        super().__init__("captured")
        self.effect, self.movie, self.fps, self.realtime = effect, movie, fps, realtime


def string_config(led_count):
    """Twinkly Strings come as two equal strings; xled_plus only needs the split to address LEDs."""
    half = led_count // 2
    return [{"first_led_id": 0, "length": half}, {"first_led_id": half, "length": led_count - half}]


def install_stub():
    folder = tempfile.mkdtemp(prefix="xled_stub_")
    os.makedirs(os.path.join(folder, "xled"))
    for name, source in XLED_STUB.items():
        with open(os.path.join(folder, "xled", name), "w") as stub_file:
            stub_file.write(source)
    sys.path.insert(0, folder)


def offline_control_class(points):
    from xled_plus.highcontrol import HighControlInterface

    class OfflineControl(HighControlInterface):
        def __init__(self, host=None, hw_address=None):
            self.host, self.hw_address = "offline", "00:00:00:00:00:00"
            self.num_leds, self.family, self.led_bytes, self.led_profile = len(points), "F", 3, "RGB"
            self.max_movies, self.version, self.string_config = 55, (2, 11, 0), string_config(len(points))
            self.layout, self.layout_bounds, self.last_rt_time = False, False, 0
            self.curr_mode = self.last_mode = "movie"

        def get_led_layout(self):
            return {"source": "3d", "coordinates": [{"x": x, "y": y, "z": z} for x, y, z in points]}

        def get_mode(self):
            return {"mode": "movie"}

        def set_mode(self, mode):
            return None

        def show_movie(self, movie_or_id, fps=None, name=""):
            raise Captured(movie=movie_or_id, fps=fps)

        def show_rt_frame(self, frame):
            return None

    return OfflineControl


def capture(module, control_class):
    from xled_plus import effect_base
    from xled_plus.samples import sample_setup
    sample_setup.setup_control = lambda: control_class()

    def launch_movie(effect):
        raise Captured(effect=effect)

    def launch_rt(effect):
        raise Captured(effect=effect, realtime=True)
    effect_base.Effect.launch_movie = launch_movie
    effect_base.Effect.launch_rt = launch_rt
    try:
        runpy.run_module(f"xled_plus.samples.{module}", run_name="__main__")
    except Captured as captured:
        return captured
    raise RuntimeError(f"{module}: nothing launched")


def movie_bytes(movie):
    if isinstance(movie, io.BytesIO):
        return movie.getvalue()
    return movie.read() if hasattr(movie, "read") else bytes(movie)


def render(captured, led_count):
    if captured.movie is not None:
        frames = split_frames(movie_bytes(captured.movie), led_count)
        return frames_from_rate(frames, captured.fps or 15), False
    effect = captured.effect
    fps = effect.preferred_fps or 8
    count = round(RT_SECONDS * fps) if captured.realtime else effect.preferred_frames
    frames = split_frames(movie_bytes(effect.make_movie(count)), led_count)
    frames = frames_from_rate(frames, fps)
    return (close_loop(frames) if captured.realtime else frames), captured.realtime


def main():
    args, points = gallery_arguments(__doc__.splitlines()[0], "a checkout of github.com/Anders-Holst/xled_plus")
    install_stub()
    sys.path.insert(0, args.source)
    control_class = offline_control_class(points)
    entries = []
    for module, title, movie_name, description in SAMPLES:
        try:
            frames, realtime = render(capture(module, control_class), len(points))
        except Exception as error:
            print(f"{module}: FAILED {type(error).__name__}: {error}", flush=True)
            continue
        frames = cap_length(frames)
        effect_id = f"xl_{module}"
        entries.append({"id": effect_id, "movie_name": movie_name, "title": title,
                        "description": f"{description}. xled_plus, Anders Holst (MIT)", "group": GROUP,
                        "file": write_movie_file(args.out, effect_id, frames)})
        print(f"{effect_id}: {len(frames)} frames, {len(frames) / 15:.0f} s{' (realtime, looped)' if realtime else ''}",
              flush=True)
    write_index(args.out, entries)


if __name__ == "__main__":
    main()
