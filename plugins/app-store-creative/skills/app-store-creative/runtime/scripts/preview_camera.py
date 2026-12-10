"""Share shot camera geometry between the story planner and FFmpeg."""
import math


WORK_SCALE = 2


def _clip(value, lower, upper):
    return min(upper, max(lower, value))


class Camera:
    def __init__(self, keyframes, source_size, output_size, mapping, duration_ms, *, timeline=None):
        if not isinstance(keyframes, list) or not 1 <= len(keyframes) <= 16:
            raise ValueError("Camera requires one to sixteen keyframes")
        self.start_ms = 0
        if timeline is not None:
            if (not isinstance(timeline, dict) or timeline.keys() != {"startMs", "durationMs"}
                    or any(type(value) is not int for value in timeline.values())):
                raise ValueError("Camera timeline requires integer startMs and durationMs")
            self.start_ms = timeline["startMs"]
            length = timeline["durationMs"]
            if not 0 <= self.start_ms < length <= 30000 or self.start_ms + duration_ms > length + 1e-6:
                raise ValueError("Shot falls outside the shared camera timeline")
            duration_ms = length
        self.output_size = output_size
        self.axes = [
            (WORK_SCALE * mapping[size] / original, WORK_SCALE * mapping[offset], WORK_SCALE * output)
            for size, offset, original, output in zip(("width", "height"), ("offsetX", "offsetY"),
                                                      source_size, output_size)
        ]
        self.content = [(max(0, origin), min(canvas, origin + scale * source))
                        for (scale, origin, canvas), source in zip(self.axes, source_size)]
        self.poses = []
        previous = -1
        for key in keyframes:
            if not isinstance(key, dict) or key.keys() != {"atMs", "center", "zoom"}:
                raise ValueError("Camera keyframes require atMs, center and zoom")
            at, center, zoom = key["atMs"], key["center"], key["zoom"]
            if type(at) is not int or not previous < at < duration_ms or (previous == -1 and at != 0):
                raise ValueError("Camera times must start at zero and increase within the shot")
            if not isinstance(center, list) or len(center) != 2 or any(
                    type(point) is not int or not 0 <= point < limit for point, limit in zip(center, source_size)):
                raise ValueError("Camera center must be a decoded source pixel [x, y]")
            if type(zoom) not in (int, float) or not 1 <= zoom <= 2.5:
                raise ValueError("Camera zoom must be 1–2.5")
            x, y = (point * scale + origin for point, (scale, origin, _) in zip(center, self.axes))
            self.poses.append((at, zoom, x, y))
            previous = at

    def view(self, time_ms):
        time_ms += self.start_ms
        pose = self.poses[-1][1:]
        for first, next_pose in zip(self.poses, self.poses[1:]):
            if time_ms < next_pose[0]:
                progress = float((time_ms - first[0]) / (next_pose[0] - first[0]))
                ease = progress * progress * (3 - 2 * progress)
                pose = tuple(a + (b - a) * ease for a, b in zip(first[1:], next_pose[1:]))
                break
        zoom, *center = pose
        window = []
        for point, (_, _, canvas), (image_start, image_end) in zip(center, self.axes, self.content):
            extent = int(canvas * (1 / zoom))
            lower, upper = sorted((image_start, image_end - extent))
            origin = _clip(_clip(point - extent / 2, lower, upper), 0, canvas - extent)
            # zoompan aligns the crop origin to the explicit yuv420p sampling grid.
            window.append((int(origin) // 2 * 2, extent))
        return window

    def project(self, rect, window):
        start, end = [], []
        for i, ((scale, origin, _), (crop, extent), output) in enumerate(
                zip(self.axes, window, self.output_size)):
            offset = rect[i] * scale + origin - crop
            start.append(math.floor(offset * output / extent + 1e-8))
            end.append(math.ceil((offset + rect[i + 2] * scale) * output / extent - 1e-8))
        return [*start, end[0] - start[0], end[1] - start[1]]

    def filter(self, fps):
        clock = f"(on*1000/{fps}+{self.start_ms})" if self.start_ms else f"on*1000/{fps}"

        def curve(index):
            value = str(self.poses[-1][index])
            for first, next_pose in reversed(list(zip(self.poses, self.poses[1:]))):
                if first[index] == next_pose[index]:
                    point = str(first[index])
                else:
                    fraction = f"({clock}-{first[0]})/{next_pose[0] - first[0]}"
                    point = f"{first[index]}+({next_pose[index] - first[index]})*ld(0)*ld(0)*(3-2*ld(0))"
                    point = f"st(0,{fraction});{point}"
                value = f"if(lt({clock},{next_pose[0]}),{point},{value})"
            return value

        origins = []
        for index, ((_, _, canvas), (image_start, image_end)) in enumerate(zip(self.axes, self.content)):
            extent = f"trunc({canvas}*(1/zoom))"
            edge = f"{image_end}-{extent}"
            origins.append(f"clip(({curve(index + 2)})-{extent}/2,min({image_start},{edge}),max({image_start},{edge}))")
        width, height = self.output_size
        return (f"format=yuv420p,zoompan=z='{curve(1)}':x='{origins[0]}':y='{origins[1]}':"
                f"d=1:s={width}x{height}:fps={fps}")
