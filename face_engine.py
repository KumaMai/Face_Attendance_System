"""
face_engine.py
Core engine: ตรวจจับและจำแนกใบหน้าด้วย OpenCV YuNet + SFace
รองรับ Python 3.13 + Windows ไม่ต้องใช้ TensorFlow
"""

import os
import cv2
import numpy as np
import pickle
from pathlib import Path

BASE_DIR     = Path(__file__).parent
MODELS_DIR   = BASE_DIR / "models"
EMBED_FILE   = BASE_DIR / "embeddings" / "face_db.pkl"

YUNET_PATH   = str(MODELS_DIR / "yunet.onnx")
SFACE_PATH   = str(MODELS_DIR / "sface.onnx")

CONFIDENCE_THRESHOLD = 0.70   # ≥70% ถือว่าจำได้


class FaceEngine:
    def __init__(self):
        self._detector  = None
        self._recognizer = None
        self._db: dict[str, list[np.ndarray]] = {}   # name → [embeddings]
        self._load_db()

    # ------------------------------------------------------------------ #
    #  โหลด / บันทึก model
    # ------------------------------------------------------------------ #
    def _get_detector(self, width: int = 640, height: int = 480):
        if self._detector is None:
            if not os.path.exists(YUNET_PATH):
                raise FileNotFoundError(f"ไม่พบ {YUNET_PATH}\nรัน: python setup_models.py ก่อน")
            self._detector = cv2.FaceDetectorYN.create(
                YUNET_PATH, "", (width, height), score_threshold=0.6, nms_threshold=0.3
            )
        else:
            self._detector.setInputSize((width, height))
        return self._detector

    def _get_recognizer(self):
        if self._recognizer is None:
            if not os.path.exists(SFACE_PATH):
                raise FileNotFoundError(f"ไม่พบ {SFACE_PATH}\nรัน: python setup_models.py ก่อน")
            self._recognizer = cv2.FaceRecognizerSF.create(SFACE_PATH, "")
        return self._recognizer

    # ------------------------------------------------------------------ #
    #  database ใบหน้า
    # ------------------------------------------------------------------ #
    def _load_db(self):
        if EMBED_FILE.exists():
            with open(EMBED_FILE, "rb") as f:
                self._db = pickle.load(f)

    def save_db(self):
        EMBED_FILE.parent.mkdir(exist_ok=True)
        with open(EMBED_FILE, "wb") as f:
            pickle.dump(self._db, f)

    def get_registered_names(self) -> list[str]:
        return sorted(self._db.keys())

    def remove_person(self, name: str):
        if name in self._db:
            del self._db[name]
            self.save_db()

    # ------------------------------------------------------------------ #
    #  ตรวจจับใบหน้าในรูป
    # ------------------------------------------------------------------ #
    def detect_faces(self, frame: np.ndarray):
        """คืน list ของ face bbox (numpy array แต่ละแถว)"""
        h, w = frame.shape[:2]
        det = self._get_detector(w, h)
        _, faces = det.detect(frame)
        if faces is None:
            return []
        return faces

    # ------------------------------------------------------------------ #
    #  เทรน / ลงทะเบียนใบหน้า
    # ------------------------------------------------------------------ #
    def train_from_folder(self, dataset_dir: str, progress_cb=None) -> dict:
        """
        เทรนใบหน้าจากโฟลเดอร์โครงสร้าง:
            dataset/
              Alice/  *.jpg *.png ...
              Bob/    *.jpg ...
        คืน dict {name: จำนวนรูปที่เทรนสำเร็จ}
        """
        results = {}
        dataset_path = Path(dataset_dir)
        persons = [d for d in dataset_path.iterdir() if d.is_dir()]

        for idx, person_dir in enumerate(persons):
            name   = person_dir.name
            images = list(person_dir.glob("*.[jJpP][pPnN][gG]")) + \
                     list(person_dir.glob("*.jpeg")) + \
                     list(person_dir.glob("*.JPEG"))
            count = 0
            embeddings = []

            for img_path in images:
                emb = self._embed_from_file(str(img_path))
                if emb is not None:
                    embeddings.append(emb)
                    count += 1

            if embeddings:
                self._db[name] = embeddings
                results[name] = count

            if progress_cb:
                progress_cb(idx + 1, len(persons), name, count)

        self.save_db()
        return results

    def add_face_from_camera(self, name: str, frame: np.ndarray) -> bool:
        """เพิ่มภาพใบหน้า 1 รูปจาก frame กล้องเข้า db"""
        emb = self._embed_from_frame(frame)
        if emb is None:
            return False
        if name not in self._db:
            self._db[name] = []
        self._db[name].append(emb)
        self.save_db()
        return True

    # ------------------------------------------------------------------ #
    #  จำแนกใบหน้า
    # ------------------------------------------------------------------ #
    def recognize(self, frame: np.ndarray):
        """
        คืน list of dict:
          { bbox, name, confidence, is_known }
        """
        faces = self.detect_faces(frame)
        results = []

        for face in faces:
            emb = self._embed_face(frame, face)
            if emb is None:
                continue

            name, confidence = self._match(emb)
            results.append({
                "bbox":       face[:4].astype(int),
                "name":       name,
                "confidence": confidence,
                "is_known":   confidence >= CONFIDENCE_THRESHOLD,
                "face_data":  face,
            })

        return results

    # ------------------------------------------------------------------ #
    #  helper
    # ------------------------------------------------------------------ #
    def _embed_from_file(self, path: str):
        img = cv2.imread(path)
        if img is None:
            return None
        return self._embed_from_frame(img)

    def _embed_from_frame(self, frame: np.ndarray):
        faces = self.detect_faces(frame)
        if len(faces) == 0:
            return None
        return self._embed_face(frame, faces[0])

    def _embed_face(self, frame: np.ndarray, face):
        try:
            rec  = self._get_recognizer()
            aligned = rec.alignCrop(frame, face)
            return rec.feature(aligned)
        except Exception:
            return None

    def _match(self, query_emb: np.ndarray):
        if not self._db:
            return "Unknown", 0.0

        best_name  = "Unknown"
        best_score = 0.0
        rec = self._get_recognizer()

        for name, embeddings in self._db.items():
            for ref_emb in embeddings:
                score = rec.match(
                    query_emb, ref_emb,
                    cv2.FaceRecognizerSF_FR_COSINE
                )
                # cosine score 0–1 → แปลงเป็น % ตามช่วงที่ใช้งานจริง
                # threshold ปกติ 0.363 → map เป็น ~70%
                pct = min(score / 0.52, 1.0)   # normalize: 0.52 ≈ "perfect match"
                if pct > best_score:
                    best_score = pct
                    best_name  = name

        return best_name, best_score

    # ------------------------------------------------------------------ #
    #  วาดผลลัพธ์บน frame (รองรับภาษาไทยด้วย Pillow)
    # ------------------------------------------------------------------ #
    def draw_results(self, frame: np.ndarray, results: list) -> np.ndarray:
        from PIL import Image, ImageDraw, ImageFont
        import os

        # แปลง BGR → RGB สำหรับ Pillow
        img_pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        draw    = ImageDraw.Draw(img_pil)

        # โหลด font ที่รองรับภาษาไทย (ลองหลาย path)
        font_size = 18
        font = None
        font_candidates = [
            "C:/Windows/Fonts/THSarabunNew.ttf",
            "C:/Windows/Fonts/tahoma.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/cordia.ttf",
            "C:/Windows/Fonts/angsa.ttf",
        ]
        for fp in font_candidates:
            if os.path.exists(fp):
                try:
                    font = ImageFont.truetype(fp, font_size)
                    break
                except Exception:
                    pass
        if font is None:
            font = ImageFont.load_default()

        for r in results:
            x, y, w, h = r["bbox"]
            name      = r["name"]
            conf      = r["confidence"]
            is_known  = r["is_known"]

            color_box  = (0, 200, 80)  if is_known else (220, 60, 60)
            color_bg   = (0, 180, 60)  if is_known else (200, 40, 40)
            label      = f"{name}  {conf*100:.0f}%" if is_known else f"Unknown  {conf*100:.0f}%"

            # วาดกรอบใบหน้า
            draw.rectangle([x, y, x + w, y + h], outline=color_box, width=2)

            # คำนวณขนาด label
            bbox_txt = draw.textbbox((0, 0), label, font=font)
            tw = bbox_txt[2] - bbox_txt[0]
            th = bbox_txt[3] - bbox_txt[1]
            pad = 6

            # พื้นหลัง label
            lx1, ly1 = x, y - th - pad * 2
            lx2, ly2 = x + tw + pad * 2, y
            if ly1 < 0:          # ถ้าชิดขอบบน ให้แสดงใต้กรอบ
                ly1, ly2 = y + h, y + h + th + pad * 2
            draw.rectangle([lx1, ly1, lx2, ly2], fill=color_bg)

            # วาดข้อความ
            draw.text((lx1 + pad, ly1 + pad // 2), label,
                      font=font, fill=(255, 255, 255))

        # แปลงกลับ RGB → BGR
        return cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)