# model_data.py - Smart Model untuk Anomaly Detection
# Menyimpan statistik historis per produk (nama_produk) 
# dan memberikan warning jika nilai menyimpang dari rata-rata

import json
import os
import math
from datetime import datetime

MODEL_FILE = "database/model_data.json"

# ==================== TOLERANSI ====================
TOLERANCE_CT = 0.9       # Rasio: jika ct < rata * (1-0.9) atau > rata * (1+0.9)
TOLERANCE_WEIGHT = 0.8   # Rasio: jika weight menyimpang lebih dari 80%
TOLERANCE_PCS = 500      # Absolut: jika pcs menyimpang lebih dari 500 pcs

def init_model():
    """Buat file model jika belum ada"""
    os.makedirs("database", exist_ok=True)
    if not os.path.exists(MODEL_FILE):
        with open(MODEL_FILE, "w", encoding="utf-8") as f:
            json.dump({}, f, indent=2)

def load_model():
    """Load model data"""
    init_model()
    try:
        with open(MODEL_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return {}

def save_model(model):
    """Simpan model data"""
    init_model()
    with open(MODEL_FILE, "w", encoding="utf-8") as f:
        json.dump(model, f, indent=2, ensure_ascii=False)

def _make_key(nama_produk, warna=""):
    """Buat key unik per produk"""
    return f"{str(nama_produk).strip().lower()}::{str(warna).strip().lower()}"

def update_model_from_items(input_items):
    """
    Update model statistik dari daftar item yang baru di-upload.
    Hanya item dengan status selesai/belum terinput/outstanding yang dipakai
    (bukan 'gagal' karena datanya belum tentu valid).
    
    Args:
        input_items: list of item dict dari extractor
    """
    model = load_model()

    for item in input_items:
        # Skip jika gagal - data mungkin tidak valid
        status = item.get("status", "").lower()
        if status == "gagal":
            continue

        key = _make_key(item.get("nama_produk", ""), item.get("warna", ""))

        try:
            ct_val = float(item.get("ct", 0) or 0)
            weight_val = float(item.get("weight", 0) or 0)
            pcs_val = float(item.get("pcs", 0) or 0)
        except:
            continue

        # Skip jika semua nol
        if ct_val == 0 and weight_val == 0 and pcs_val == 0:
            continue

        if key not in model:
            model[key] = {
                "nama_produk": item.get("nama_produk", ""),
                "warna": item.get("warna", ""),
                "ct": {"values": [], "mean": None, "std": None},
                "weight": {"values": [], "mean": None, "std": None},
                "pcs": {"values": [], "mean": None, "std": None},
                "sample_count": 0,
                "last_updated": None
            }

        entry = model[key]

        # Tambahkan nilai baru (simpan max 100 nilai terakhir)
        if ct_val > 0:
            entry["ct"]["values"].append(ct_val)
            entry["ct"]["values"] = entry["ct"]["values"][-100:]

        if weight_val > 0:
            entry["weight"]["values"].append(weight_val)
            entry["weight"]["values"] = entry["weight"]["values"][-100:]

        if pcs_val > 0:
            entry["pcs"]["values"].append(pcs_val)
            entry["pcs"]["values"] = entry["pcs"]["values"][-100:]

        # Recalculate statistics
        for field in ["ct", "weight", "pcs"]:
            vals = entry[field]["values"]
            if len(vals) > 0:
                mean = sum(vals) / len(vals)
                variance = sum((v - mean) ** 2 for v in vals) / len(vals)
                std = math.sqrt(variance)
                entry[field]["mean"] = round(mean, 4)
                entry[field]["std"] = round(std, 4)

        entry["sample_count"] = max(
            len(entry["ct"]["values"]),
            len(entry["weight"]["values"]),
            len(entry["pcs"]["values"])
        )
        entry["last_updated"] = datetime.now().isoformat()

    save_model(model)
    print(f"✅ Model diupdate: {len(input_items)} items diproses")

def check_anomaly(nama_produk, warna, ct=None, weight=None, pcs=None):
    """
    Cek apakah nilai ct/weight/pcs menyimpang dari model historis.
    
    Returns:
        dict: {
            "ct": {"alert": bool, "message": str, "mean": float, "deviation": float},
            "weight": {"alert": bool, "message": str, ...},
            "pcs": {"alert": bool, "message": str, ...},
            "has_model": bool,
            "sample_count": int
        }
    """
    model = load_model()
    key = _make_key(nama_produk, warna)

    result = {
        "ct": {"alert": False, "message": "", "mean": None, "deviation": None},
        "weight": {"alert": False, "message": "", "mean": None, "deviation": None},
        "pcs": {"alert": False, "message": "", "mean": None, "deviation": None},
        "has_model": False,
        "sample_count": 0
    }

    if key not in model:
        return result

    entry = model[key]
    result["has_model"] = True
    result["sample_count"] = entry.get("sample_count", 0)

    # Butuh minimal 3 sampel untuk mulai memberikan warning
    if result["sample_count"] < 3:
        return result

    # --- CT Check ---
    if ct is not None:
        try:
            ct_val = float(ct)
            ct_mean = entry["ct"].get("mean")
            if ct_mean and ct_mean > 0:
                deviation = abs(ct_val - ct_mean) / ct_mean
                result["ct"]["mean"] = ct_mean
                result["ct"]["deviation"] = round(deviation * 100, 1)
                if deviation > TOLERANCE_CT:
                    result["ct"]["alert"] = True
                    result["ct"]["message"] = (
                        f"CT {ct_val}s menyimpang {round(deviation*100,1)}% dari rata-rata ({ct_mean}s)"
                    )
        except:
            pass

    # --- Weight Check ---
    if weight is not None:
        try:
            w_val = float(weight)
            w_mean = entry["weight"].get("mean")
            if w_mean and w_mean > 0:
                deviation = abs(w_val - w_mean) / w_mean
                result["weight"]["mean"] = w_mean
                result["weight"]["deviation"] = round(deviation * 100, 1)
                if deviation > TOLERANCE_WEIGHT:
                    result["weight"]["alert"] = True
                    result["weight"]["message"] = (
                        f"Weight {w_val}g menyimpang {round(deviation*100,1)}% dari rata-rata ({w_mean}g)"
                    )
        except:
            pass

    # --- PCS Check ---
    if pcs is not None:
        try:
            pcs_val = float(pcs)
            pcs_mean = entry["pcs"].get("mean")
            if pcs_mean and pcs_mean > 0:
                deviation_abs = abs(pcs_val - pcs_mean)
                result["pcs"]["mean"] = pcs_mean
                result["pcs"]["deviation"] = round(deviation_abs, 0)
                if deviation_abs > TOLERANCE_PCS:
                    result["pcs"]["alert"] = True
                    result["pcs"]["message"] = (
                        f"PCS {int(pcs_val)} menyimpang {int(deviation_abs)} pcs dari rata-rata ({int(pcs_mean)})"
                    )
        except:
            pass

    return result

def enrich_items_with_warnings(input_items):
    """
    Tambahkan field 'warnings' ke setiap item berdasarkan anomaly detection.
    Tidak mengubah nilai apapun, hanya menambahkan informasi peringatan.
    
    Args:
        input_items: list of item dict
    
    Returns:
        list of item dict dengan field 'warnings' ditambahkan
    """
    for item in input_items:
        anomaly = check_anomaly(
            nama_produk=item.get("nama_produk", ""),
            warna=item.get("warna", ""),
            ct=item.get("ct"),
            weight=item.get("weight"),
            pcs=item.get("pcs")
        )

        warnings = {}

        if anomaly["ct"]["alert"]:
            warnings["ct"] = anomaly["ct"]["message"]
        if anomaly["weight"]["alert"]:
            warnings["weight"] = anomaly["weight"]["message"]
        if anomaly["pcs"]["alert"]:
            warnings["pcs"] = anomaly["pcs"]["message"]

        # Tambahkan metadata model jika ada
        if anomaly["has_model"]:
            warnings["_model_info"] = {
                "sample_count": anomaly["sample_count"],
                "ct_mean": anomaly["ct"].get("mean"),
                "weight_mean": anomaly["weight"].get("mean"),
                "pcs_mean": anomaly["pcs"].get("mean"),
            }

        item["warnings"] = warnings

    return input_items

def get_model_stats():
    """Ambil statistik model untuk debugging/monitoring"""
    model = load_model()
    summary = []
    for key, entry in model.items():
        summary.append({
            "key": key,
            "nama_produk": entry.get("nama_produk"),
            "warna": entry.get("warna"),
            "sample_count": entry.get("sample_count", 0),
            "ct_mean": entry["ct"].get("mean"),
            "weight_mean": entry["weight"].get("mean"),
            "pcs_mean": entry["pcs"].get("mean"),
            "last_updated": entry.get("last_updated")
        })
    return sorted(summary, key=lambda x: x["sample_count"], reverse=True)