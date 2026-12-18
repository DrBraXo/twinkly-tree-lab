"""Minimal Twinkly local API client (xled protocol, fw 2.x multi-movie)."""
import base64
import json
import os
import socket
import urllib.request
import uuid

SUCCESS_CODE = 1000
TIMEOUT_SECONDS = 10
UPLOAD_TIMEOUT_SECONDS = 120
RT_PORT = 7777
RT_FRAGMENT_BYTES = 900
RT_PROTOCOL_FRAGMENTED = 3


class TwinklyError(RuntimeError):
    pass


class TwinklyClient:
    def __init__(self, host):
        self.host = host
        self.base = f"http://{host}/xled/v1"
        self.token = None
        self.rt_socket = None

    def _request(self, path, body=None, raw=None, method=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        method = method or ("POST" if data is not None else "GET")
        request = urllib.request.Request(f"{self.base}/{path}", data=data, method=method)
        request.add_header("Content-Type", "application/octet-stream" if raw is not None else "application/json")
        if self.token:
            request.add_header("X-Auth-Token", self.token)
        timeout = UPLOAD_TIMEOUT_SECONDS if raw is not None else TIMEOUT_SECONDS
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read() or b"{}")
        if result.get("code", SUCCESS_CODE) != SUCCESS_CODE:
            raise TwinklyError(f"{path}: {result}")
        return result

    def login(self):
        challenge = base64.b64encode(os.urandom(32)).decode()
        result = self._request("login", {"challenge": challenge})
        self.token = result["authentication_token"]
        self._request("verify", {"challenge-response": result["challenge-response"]})
        return self

    def get(self, path):
        return self._request(path)

    def layout(self):
        return [(point["x"], point["y"], point["z"]) for point in self.get("led/layout/full")["coordinates"]]

    def upload_movie(self, name, frames, fps):
        leds_per_frame = len(frames[0]) // 3
        created = self._request("movies/new", {
            "name": name,
            "unique_id": str(uuid.uuid4()).upper(),
            "descriptor_type": "rgb_raw",
            "leds_per_frame": leds_per_frame,
            "frames_number": len(frames),
            "fps": fps,
        })
        self._request("movies/full", raw=b"".join(frames))
        return created

    def play_movie(self, movie_id):
        self._request("movies/current", {"id": movie_id})
        self._request("led/mode", {"mode": "movie"})

    def show_effect(self, effect_id):
        """A built-in firmware effect (0..effects_number-1): no movie memory involved."""
        self._request("led/effects/current", {"effect_id": int(effect_id)})
        return self.set_mode("effect")

    def set_mode(self, mode):
        return self._request("led/mode", {"mode": mode})

    def playing(self):
        """(mode, current movie id or None): what to come back to after showing something in realtime mode."""
        mode = self.get("led/mode")["mode"]
        return mode, self.get("movies/current").get("id") if mode == "movie" else None

    def resume(self, playing):
        mode, movie_id = playing
        if movie_id is not None:
            self.play_movie(movie_id)
        else:
            self.set_mode(mode)

    def send_rt_frame(self, frame):
        """Shows one rgb_raw frame in realtime mode; nothing is stored on the device."""
        return self._request("led/rt/frame", raw=frame)

    def send_rt_udp(self, frame):
        """Realtime frame over UDP in 900-byte fragments: the HTTP endpoint manages only ~5 frames per second."""
        if self.rt_socket is None:
            self.rt_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        token = base64.b64decode(self.token)
        for number, offset in enumerate(range(0, len(frame), RT_FRAGMENT_BYTES)):
            header = bytes([RT_PROTOCOL_FRAGMENTED]) + token + bytes([0, 0, number])
            self.rt_socket.sendto(header + frame[offset:offset + RT_FRAGMENT_BYTES], (self.host, RT_PORT))

    def delete_all_movies(self):
        """Removes every uploaded movie and the playlist; device must not be in movie/playlist mode."""
        return self._request("movies", method="DELETE")
