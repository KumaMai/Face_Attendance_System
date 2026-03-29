"""
setup_models.py
ดาวน์โหลด YuNet และ SFace model จาก OpenCV Zoo อัตโนมัติ
รันครั้งแรกก่อนใช้งาน: python setup_models.py
"""

import urllib.request
import os
import sys

MODELS = {
    "yunet.onnx": "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "sface.onnx": "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}

MODELS_DIR = os.path.join(os.path.dirname(__file__), "models")


def download_models():
    os.makedirs(MODELS_DIR, exist_ok=True)
    all_ok = True

    for filename, url in MODELS.items():
        dest = os.path.join(MODELS_DIR, filename)
        if os.path.exists(dest):
            print(f"  ✓ {filename} มีอยู่แล้ว")
            continue

        print(f"  ⬇ กำลังดาวน์โหลด {filename}...")
        try:
            def progress(count, block_size, total_size):
                if total_size > 0:
                    pct = int(count * block_size * 100 / total_size)
                    sys.stdout.write(f"\r     {min(pct,100)}%")
                    sys.stdout.flush()

            urllib.request.urlretrieve(url, dest, reporthook=progress)
            print(f"\r  ✓ {filename} ดาวน์โหลดเสร็จแล้ว")
        except Exception as e:
            print(f"\n  ✗ ดาวน์โหลด {filename} ไม่สำเร็จ: {e}")
            all_ok = False

    return all_ok


if __name__ == "__main__":
    print("=" * 50)
    print("  Face Attendance System — ตั้งค่า Models")
    print("=" * 50)

    if download_models():
        print("\n✅ พร้อมใช้งานแล้ว!")
        print("   ขั้นตอนต่อไป:")
        print("   1. python train.py        → เทรนใบหน้า")
        print("   2. python app.py          → เปิดระบบหลัก")
    else:
        print("\n⚠️  บางไฟล์ดาวน์โหลดไม่สำเร็จ กรุณาลองใหม่")
