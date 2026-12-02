"""Downloads the 3 model files from Google Drive if they are missing."""
import config as C


def ensure_models(log=print):
    import gdown
    C.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for path, file_id in C.DRIVE_FILES.items():
        if path.exists() and path.stat().st_size > 0:
            continue
        log(f"Downloading {path.name} ...")
        gdown.download(id=file_id, output=str(path), quiet=False)
        if not path.exists() or path.stat().st_size == 0:
            raise RuntimeError(
                f"Could not download {path.name}. Make sure the Drive file is shared as "
                f"'Anyone with the link', or copy it manually into the models/ folder."
            )
    log("All models ready.")


if __name__ == "__main__":
    ensure_models()
