# app.py
from flask import Flask, render_template, request, jsonify, send_file
import os
import json
from io import StringIO
from extractor import extract_excel
from system import run_automation, is_automation_running
from history import save_to_history, get_all_history, filter_history, get_history_summary, get_history_detail, export_history_csv
from model_data import get_model_stats, update_model_from_items
import threading

app = Flask(__name__)
UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/history")
def history_page():
    return render_template("history.html")

@app.route("/mapping-manager")
def mapping_manager():
    return render_template("mapping.html")

@app.route("/upload", methods=["POST"])
def upload():
    """Upload dan parse Excel file"""
    try:
        excel_file = request.files["excel"]
        sheet = request.form["sheet"]
        shift = request.form["shift"]
        tanggal = request.form["tanggal"]
        shift_head = request.form["shift_head"]
        qc = request.form["qc"]

        # Validasi input
        if not excel_file or not excel_file.filename:
            return jsonify({"status": "error", "message": "File tidak ditemukan"}), 400
        
        if not all([sheet, shift, tanggal, shift_head, qc]):
            return jsonify({"status": "error", "message": "Semua field harus diisi"}), 400

        # Simpan file
        save_path = os.path.join(UPLOAD_FOLDER, excel_file.filename)
        excel_file.save(save_path)

        # Extract data
        try:
            extracted = extract_excel(save_path, sheet, shift, tanggal, shift_head, qc)
        except Exception as e:
            return jsonify({"status": "error", "message": f"Gagal parse Excel: {str(e)}"}), 400

        header = extracted[0]
        results = extracted

        return jsonify({
            "status": "success",
            "header": header,
            "input": results
        })
    
    except Exception as e:
        return jsonify({"status": "error", "message": f"Error upload: {str(e)}"}), 500

@app.route("/data")
def get_data():
    """Ambil data dari data.json"""
    try:
        if not os.path.exists("database/data.json"):
            return jsonify({"status": "empty", "data": []})

        with open("database/data.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        # Pastikan format valid
        if isinstance(data, list) and len(data) >= 2:
            return jsonify({"status": "ok", "data": data})
        else:
            return jsonify({"status": "empty", "data": []})
    except Exception as e:
        print(f"Error reading data.json: {str(e)}")
        return jsonify({"status": "error", "message": str(e), "data": []}), 500

@app.route("/save-json", methods=["POST"])
def save_json():
    """Simpan data yang sudah di-edit + update model statistik"""
    try:
        data = request.get_json()

        if not data:
            return jsonify({"status": "error", "message": "Data kosong"}), 400

        with open("database/data.json", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

        # Update model dari data yang baru disimpan
        # Model belajar dari data yang sudah dikonfirmasi user (setelah Save)
        try:
            if isinstance(data, list) and len(data) >= 2:
                input_items = data[1].get("input", [])
                if input_items:
                    update_model_from_items(input_items)
        except Exception as model_err:
            # Jangan gagalkan save hanya karena model error
            print(f"⚠️ Model update warning: {model_err}")

        return jsonify({"status": "ok"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/reset", methods=["POST"])
def reset():
    """Reset data.json"""
    try:
        data = [
            {
                "qc": "",
                "sheet": "",
                "shift": "",
                "shift_head": "",
                "tanggal": ""
            },
            {
                "input": []
            }
        ]

        with open("database/data.json", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

        return jsonify({"status": "ok"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/automation-status", methods=["GET"])
def automation_status():
    """Cek apakah automation sedang berjalan"""
    return jsonify({
        "status": "ok",
        "running": is_automation_running()
    })

@app.route("/run-bot", methods=["POST"])
def run_bot():
    """Trigger automation dengan protection agar hanya 1x jalan"""
    
    # Cek apakah automation sudah berjalan
    if is_automation_running():
        return jsonify({
            "status": "error",
            "message": "❌ Automation sudah berjalan! Tunggu hingga selesai.",
            "running": True
        }), 409  # 409 Conflict

    # Jalankan automation di thread terpisah agar tidak block Flask
    try:
        automation_thread = threading.Thread(target=run_automation, daemon=False)
        automation_thread.start()
        
        return jsonify({
            "status": "ok",
            "message": "✅ Automation dimulai...",
            "running": True
        })
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": f"Gagal start automation: {str(e)}",
            "running": False
        }), 500

@app.route("/api/mapping/load", methods=["GET"])
def api_mapping_load():
    """Load current Excel mapping"""
    try:
        with open("database/excell_mapping.json", "r", encoding="utf-8") as f:
            mapping = json.load(f)
        
        return jsonify({
            "status": "ok",
            "data": mapping
        })
    except FileNotFoundError:
        return jsonify({"status": "error", "message": "Mapping file not found"}), 404
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
 
@app.route("/api/mapping/save", methods=["POST"])
def api_mapping_save():
    """Save Excel mapping"""
    try:
        mapping_data = request.get_json()
        
        if not mapping_data:
            return jsonify({"status": "error", "message": "No data provided"}), 400
        
        # Validate required fields
        required_fields = ["row_start", "spk_rule", "columns", "shift_columns", "downtime", "reject"]
        for field in required_fields:
            if field not in mapping_data:
                return jsonify({"status": "error", "message": f"Missing required field: {field}"}), 400
        
        # Save to file
        with open("excell_mapping.json", "w", encoding="utf-8") as f:
            json.dump(mapping_data, f, indent=2, ensure_ascii=False)
        
        return jsonify({
            "status": "ok",
            "message": "Mapping saved successfully"
        })
    
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
 
@app.route("/api/mapping/reset", methods=["POST"])
def api_mapping_reset():
    """Reset mapping to default"""
    try:
        default_mapping = {
            "row_start": 8,

            "spk_rule": "^RPI-MMG-\\d{4}-\\d{5}$",

            "columns": {
                "spk": "F",
                "no_mc": "C",
                "nama_produk": "D",
                "warna": "E"
            },

            "shift_columns": {
                "S1": { "weight": "N", "ct": "H", "cavity": "S", "qty": "AF" },
                "S2": { "weight": "O", "ct": "I", "cavity": "T", "qty": "AG" },
                "S3": { "weight": "P", "ct": "J", "cavity": "U", "qty": "AH" }
            },

            "downtime": {
                "mold": {
                "S1": { "minute": "HD", "note": "HE" },
                "S2": { "minute": "JH", "note": "JI" },
                "S3": { "minute": "LL", "note": "LM" }
                },
                "machine": {
                "S1": { "minute": "HH", "note": "HI" },
                "S2": { "minute": "JL", "note": "JM" },
                "S3": { "minute": "LP", "note": "LQ" }
                },
                "LISTRIK": {
                "S1": { "minute": "HL", "note": "HM" },
                "S2": { "minute": "JP", "note": "JQ" },
                "S3": { "minute": "LT", "note": "LU" }
                },
                "OPERATOR": {
                "S1": { "minute": "HP", "note": "HQ" },
                "S2": { "minute": "JT", "note": "JU" },
                "S3": { "minute": "LX", "note": "LY" }
                },
                "BAHAN": {
                "S1": { "minute": "HT", "note": "HU" },
                "S2": { "minute": "JX", "note": "JY" },
                "S3": { "minute": "MB", "note": "MC" }
                },
                "STANDBY": {
                "S1": { "minute": "HX", "note": "HY" },
                "S2": { "minute": "KB", "note": "KC" },
                "S3": { "minute": "MF", "note": "MG" }
                },
                "WARNA": {
                "S1": { "minute": "IB", "note": "IC" },
                "S2": { "minute": "KF", "note": "KG" },
                "S3": { "minute": "MJ", "note": "MK" }
                },
                "SETTER": {
                "S1": { "minute": "IF", "note": "IG" },
                "S2": { "minute": "KJ", "note": "KK" },
                "S3": { "minute": "MN", "note": "MO" }
                },
                "EVALUASI QC": {
                "S1": { "minute": "IJ", "note": "IK" },
                "S2": { "minute": "KN", "note": "KO" },
                "S3": { "minute": "MR", "note": "MS" }
                },
                "SETUP": {
                "S1": { "minute": "IN", "note": "IO" },
                "S2": { "minute": "KR", "note": "KS" },
                "S3": { "minute": "MV", "note": "MW" }
                },
                "TROUBLESHOOTING": {
                "S1": { "minute": "IR", "note": "IS" },
                "S2": { "minute": "KV", "note": "KW" },
                "S3": { "minute": "MZ", "note": "NA" }
                },
                "LIBUR": {
                "S1": { "minute": "IV", "note": "IW" },
                "S2": { "minute": "KZ", "note": "LA" },
                "S3": { "minute": "ND", "note": "NE" }
                },
                "LAIN-LAIN": {
                "S1": { "minute": "IZ", "note": "JA" },
                "S2": { "minute": "LD", "note": "LE" },
                "S3": { "minute": "NH", "note": "NI" }
                }
            },

            "reject": {
                "S1": [
                { "reason": "WASTE SISIRAN", "weight": "AS", "note": "SISIRAN" },
                { "reason": "WASTE INJECTION", "weight": "AU", "note": "SAPUAN" },
                { "reason": "TIDAK JADI", "weight": "AW", "note": "BLENDING" },
                { "reason": "BINTIK HITAM", "weight": "AY", "note": "BINTIK HITAM" },
                { "reason": "TIDAK JADI", "weight": "BA", "note": "LENGKET" },
                { "reason": "TIDAK JADI", "weight": "BC", "note": "KROWAK" },
                { "reason": "TIDAK JADI", "weight": "BE", "note": "GATE LOBANG" },
                { "reason": "TIDAK JADI", "weight": "BG", "note": "GOSONG" },
                { "reason": "TIDAK JADI", "weight": "BI", "note": "GELOMBANG" },
                { "reason": "TIDAK JADI", "weight": "BK", "note": "RING MENYEMPIT" },
                { "reason": "TIDAK JADI", "weight": "BM", "note": "SNAP MELIPAT" },
                { "reason": "TIDAK JADI", "weight": "BQ", "note": "SOBEK" },
                { "reason": "TIDAK JADI", "weight": "BU", "note": "LAIN-LAIN" },
                { "reason": "TIDAK JADI", "weight": "BW", "note": "FLASH" },
                { "reason": "WARNA", "weight": "BY", "note": "WARNA" },
                { "reason": "WASTE SAMPLE QC", "weight": "CA", "note": "SAMPLE QC" },
                { "reason": "WASTE RUNNER", "weight": "CC", "note": "RUNNER" },
                { "reason": "WASTE INJECTION", "weight": "CE", "note": "TRIAL" }
                ],

                "S2": [
                { "reason": "WASTE SISIRAN", "weight": "CN", "note": "SISIRAN" },
                { "reason": "WASTE INJECTION", "weight": "CP", "note": "SAPUAN" },
                { "reason": "TIDAK JADI", "weight": "CR", "note": "BLENDING" },
                { "reason": "BINTIK HITAM", "weight": "CT", "note": "BINTIK HITAM" },
                { "reason": "TIDAK JADI", "weight": "CV", "note": "LENGKET" },
                { "reason": "TIDAK JADI", "weight": "CX", "note": "KROWAK" },
                { "reason": "TIDAK JADI", "weight": "CZ", "note": "GATE LOBANG" },
                { "reason": "TIDAK JADI", "weight": "DB", "note": "GOSONG" },
                { "reason": "TIDAK JADI", "weight": "DD", "note": "GELOMBANG" },
                { "reason": "TIDAK JADI", "weight": "DF", "note": "RING MENYEMPIT" },
                { "reason": "TIDAK JADI", "weight": "DH", "note": "SNAP MELIPAT" },
                { "reason": "TIDAK JADI", "weight": "DL", "note": "SOBEK" },
                { "reason": "TIDAK JADI", "weight": "DP", "note": "LAIN-LAIN" },
                { "reason": "TIDAK JADI", "weight": "DR", "note": "FLASH" },
                { "reason": "WARNA", "weight": "DT", "note": "WARNA" },
                { "reason": "WASTE SAMPLE QC", "weight": "DV", "note": "SAMPLE QC" },
                { "reason": "WASTE RUNNER", "weight": "DX", "note": "RUNNER" },
                { "reason": "WASTE INJECTION", "weight": "DZ", "note": "TRIAL" }
                ],

                "S3": [
                { "reason": "WASTE SISIRAN", "weight": "EI", "note": "SISIRAN" },
                { "reason": "WASTE INJECTION", "weight": "EK", "note": "SAPUAN" },
                { "reason": "TIDAK JADI", "weight": "EM", "note": "BLENDING" },
                { "reason": "BINTIK HITAM", "weight": "EO", "note": "BINTIK HITAM" },
                { "reason": "TIDAK JADI", "weight": "EQ", "note": "LENGKET" },
                { "reason": "TIDAK JADI", "weight": "ES", "note": "KROWAK" },
                { "reason": "TIDAK JADI", "weight": "EU", "note": "GATE LOBANG" },
                { "reason": "TIDAK JADI", "weight": "EW", "note": "GOSONG" },
                { "reason": "TIDAK JADI", "weight": "EY", "note": "GELOMBANG" },
                { "reason": "TIDAK JADI", "weight": "FA", "note": "RING MENYEMPIT" },
                { "reason": "TIDAK JADI", "weight": "FC", "note": "SNAP MELIPAT" },
                { "reason": "TIDAK JADI", "weight": "FG", "note": "SOBEK" },
                { "reason": "TIDAK JADI", "weight": "FK", "note": "LAIN-LAIN" },
                { "reason": "TIDAK JADI", "weight": "FM", "note": "FLASH" },
                { "reason": "WARNA", "weight": "FO", "note": "WARNA" },
                { "reason": "WASTE SAMPLE QC", "weight": "FQ", "note": "SAMPLE QC" },
                { "reason": "WASTE RUNNER", "weight": "FS", "note": "RUNNER" },
                { "reason": "WASTE INJECTION", "weight": "FU", "note": "TRIAL" }
                ]
            }
        }

        
        with open("excell_mapping.json", "w", encoding="utf-8") as f:
            json.dump(default_mapping, f, indent=2, ensure_ascii=False)
        
        return jsonify({
            "status": "ok",
            "message": "Mapping reset to default"
        })
    
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
 

# ==================== HISTORY ENDPOINTS ====================

@app.route("/api/history", methods=["GET"])
def api_get_history():
    """Get all history atau filter"""
    try:
        tanggal = request.args.get("tanggal")
        shift = request.args.get("shift")
        search = request.args.get("search")
        
        filtered = filter_history(tanggal=tanggal, shift=shift, search_term=search)
        
        return jsonify({
            "status": "ok",
            "count": len(filtered),
            "data": filtered
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/api/history/summary", methods=["GET"])
def api_history_summary():
    """Get history summary statistics"""
    try:
        summary = get_history_summary()
        return jsonify({
            "status": "ok",
            "data": summary
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/api/history/<run_id>", methods=["GET"])
def api_history_detail(run_id):
    """Get detail of specific history run"""
    try:
        detail = get_history_detail(run_id)
        if detail:
            return jsonify({
                "status": "ok",
                "data": detail
            })
        else:
            return jsonify({"status": "error", "message": "Run ID not found"}), 404
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/api/history/export", methods=["GET"])
def api_export_history():
    """Export history to CSV"""
    try:
        tanggal = request.args.get("tanggal")
        shift = request.args.get("shift")
        
        csv_content = export_history_csv(tanggal=tanggal, shift=shift)
        
        return send_file(
            StringIO(csv_content),
            mimetype="text/csv",
            as_attachment=True,
            download_name=f"history_{tanggal or 'all'}.csv"
        )
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/api/history/save-current", methods=["POST"])
def api_save_current_history():
    """Save current data.json to history"""
    try:
        if not os.path.exists("database/data.json"):
            return jsonify({"status": "error", "message": "No current data to save"}), 400
        
        with open("database/data.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        
        if not data or len(data) < 2:
            return jsonify({"status": "error", "message": "Invalid data format"}), 400
        
        metadata = data[0]
        input_data = data[1].get("input", [])
        
        run_id = save_to_history(metadata, input_data)
        
        if run_id:
            return jsonify({
                "status": "ok",
                "message": "History saved",
                "run_id": run_id
            })
        else:
            return jsonify({"status": "error", "message": "Failed to save history"}), 500
    
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# ==================== END HISTORY ENDPOINTS ====================

if __name__ == "__main__":
    app.run(debug=True)
# ==================== MODEL STATS ENDPOINT ====================

@app.route("/api/model-stats", methods=["GET"])
def api_model_stats():
    """Get smart model statistics per produk"""
    try:
        stats = get_model_stats()
        return jsonify({
            "status": "ok",
            "count": len(stats),
            "data": stats
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/api/model-stats/rebuild", methods=["POST"])
def api_model_rebuild():
    """Rebuild model dari seluruh history yang ada"""
    try:
        import os
        if not os.path.exists("database/history.json"):
            return jsonify({"status": "error", "message": "History kosong"}), 400
        
        with open("database/history.json", "r", encoding="utf-8") as f:
            history = json.load(f)
        
        total_items = 0
        for entry in history:
            items = entry.get("input_data", [])
            if items:
                update_model_from_items(items)
                total_items += len(items)
        
        return jsonify({
            "status": "ok",
            "message": f"Model dibangun ulang dari {len(history)} run, {total_items} items"
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# ==================== END MODEL STATS ENDPOINT ====================