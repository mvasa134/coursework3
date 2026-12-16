import base64
import os
import re
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def generate() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    private_raw = key.private_numbers().private_value.to_bytes(32, "big")
    public_raw = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return b64url(public_raw), b64url(private_raw)


def main() -> None:
    pub, priv = generate()
    lines = {"WEB_PUSH_VAPID_PUBLIC_KEY": pub, "WEB_PUSH_VAPID_PRIVATE_KEY": priv}
    if "--write" in sys.argv:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
        text = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
        for k, v in lines.items():
            if re.search(rf"^{k}=.*$", text, flags=re.M):
                text = re.sub(rf"^{k}=.*$", f"{k}={v}", text, flags=re.M)
            else:
                text += f"\n{k}={v}"
        open(path, "w", encoding="utf-8").write(text.rstrip("\n") + "\n")
        print(f"Ключі записано в {path}. Перезапустіть застосунок.")
    else:
        for k, v in lines.items():
            print(f"{k}={v}")


if __name__ == "__main__":
    main()
