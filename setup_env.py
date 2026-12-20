"""Generate private local credentials once. Existing .env is preserved."""

from pathlib import Path
from secrets import token_hex

if __name__ == "__main__":
    lines = Path(".env.example").read_text(encoding="utf-8").splitlines()
    with Path(".env").open("x", encoding="utf-8") as file:
        for line in lines:
            key = line.partition("=")[0]
            if key in {"POSTGRES_PASSWORD", "JWT_SECRET", "S3_SECRET"}:
                line = f"{key}={token_hex(32)}"
            print(line, file=file)
