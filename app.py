# app.py
from flask import Flask, render_template, request, jsonify, send_file
import os
import json
from io import StringIO
from extractor import extract_excel
from system import run_automation, is_automation_running
from history import save_to_history, get_all_history, filter_history, get_history_summary, get_history_detail, export_history_csv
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
    """Simpan data yang sudah di-edit"""
    try:
        data = request.get_json()

        if not data:
            return jsonify({"status": "error", "message": "Data kosong"}), 400

        with open("database/data.json", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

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