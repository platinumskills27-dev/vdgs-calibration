import hashlib
import json

from tests.notify import send
from tests.paths import TEST_DIR


def main():
    for case in ["01", "13"]:
        path = TEST_DIR / "results" / case
        manifest = json.loads((path / "proof.json").read_text())
        video = path / manifest["name"]
        assert json.loads((path / "validation.json").read_text())["final_rgb"]
        assert (
            manifest["frames"] == 900
            and hashlib.sha256(video.read_bytes()).hexdigest() == manifest["sha256"]
        )
        assert (
            hashlib.sha256((path / "extrinsics.json").read_bytes()).hexdigest()
            == manifest["pose_sha256"]
        )
        print(
            case,
            send(
                "layout-video" + case,
                "--video",
                video.name,
                "--video-cover",
                "cover.jpg",
                cwd=path,
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
