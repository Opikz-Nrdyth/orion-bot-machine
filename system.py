import json
import time
import traceback
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from selenium.common.exceptions import (
    TimeoutException, NoSuchElementException, StaleElementReferenceException,
    ElementClickInterceptedException, WebDriverException
)
import threading

try:
    from history import save_to_history
except ImportError:
    save_to_history = None  # History module optional

# Global variable untuk track status automation
automation_running = False
automation_lock = threading.Lock()

def is_automation_running():
    """Check apakah automation sedang berjalan"""
    return automation_running

def set_automation_running(status):
    """Set status automation dengan thread-safe"""
    global automation_running
    with automation_lock:
        automation_running = status

def log_error(item, error_msg, error_detail=""):
    """Format error message dengan bahasa Indonesia"""
    item["status"] = "gagal"
    full_error = error_msg
    if error_detail:
        full_error += f" | Detail: {error_detail}"
    item["note"] = full_error
    print(f"❌ ERROR SPK {item['spk']}: {full_error}")

def run_automation(data_file="database/data.json"):
    """Main automation function dengan error handling & retry mechanism"""
    
    # Cek apakah automation sudah berjalan
    if is_automation_running():
        print("⚠️  Automation sudah berjalan! Tunggu hingga selesai.")
        return {"status": "error", "message": "Automation sudah berjalan"}
    
    set_automation_running(True)
    driver = None
    
    try:
        # ===== Load data JSON =====
        with open(data_file, "r") as f:
            data = json.load(f)

        global_data = data[0]
        inputs = data[1]["input"]
        
        # Count data yang perlu diinput
        pending_count = sum(1 for item in inputs if item["status"] == "belum terinput")
        print(f"\n{'='*60}")
        print(f"🚀 MULAI AUTOMATION - {pending_count} data akan diinput")
        print(f"{'='*60}\n")

        # ===== Setup Chrome dengan profile =====
        try:
            chrome_options = Options()
            chrome_options.add_argument(r"user-data-dir=C:\orion\chrome-profile")
            driver = webdriver.Chrome(
                service=Service(ChromeDriverManager().install()), 
                options=chrome_options
            )
            driver.maximize_window()
            print("✅ Chrome driver initialized")
        except Exception as e:
            set_automation_running(False)
            log_error(
                {"spk": "SYSTEM", "status": "gagal", "note": ""},
                "Gagal membuat Chrome driver",
                str(e)
            )
            return {"status": "error", "message": "Gagal setup Chrome"}

        # ===== Buka website =====
        try:
            driver.get("https://orion.mmmplas.id/ProductionReceive/create")
            print("✅ Website dibuka")
        except Exception as e:
            set_automation_running(False)
            log_error(
                {"spk": "SYSTEM", "status": "gagal", "note": ""},
                "Gagal membuka website Orion",
                str(e)
            )
            driver.quit()
            return {"status": "error", "message": "Gagal buka website"}

        # Tunggu overlay hilang & halaman siap
        try:
            WebDriverWait(driver, 60).until(
                EC.presence_of_element_located((By.ID, "select2-RefSPKID-container"))
            )
            print("✅ Halaman siap digunakan")
        except TimeoutException:
            set_automation_running(False)
            log_error(
                {"spk": "SYSTEM", "status": "gagal", "note": ""},
                "Timeout: Halaman tidak siap setelah 60 detik",
                "SPK dropdown tidak muncul"
            )
            driver.quit()
            return {"status": "error", "message": "Halaman timeout"}

        # ===== Loop semua input =====
        completed = 0
        skipped = 0
        failed = 0

        for idx, item in enumerate(inputs, 1):
            if item["status"] != "belum terinput":
                skipped += 1
                continue

            print(f"\n[{idx}/{len(inputs)}] Processing SPK: {item['spk']}")
            
            # Retry logic 3x jika gagal
            retry_count = 0
            max_retries = 3
            input_success = False

            while retry_count < max_retries and not input_success:
                try:
                    retry_count += 1
                    if retry_count > 1:
                        print(f"   🔄 Retry {retry_count}/{max_retries}...")
                        time.sleep(2)
                        # Refresh halaman sebelum retry
                        driver.refresh()
                        WebDriverWait(driver, 60).until(
                            EC.presence_of_element_located((By.ID, "select2-RefSPKID-container"))
                        )

                    # Tunggu overlay dengan tolerance
                    wait_for_overlay(driver, timeout=90, refresh_on_fail=False)

                    # 1. Input SPK
                    _input_spk(driver, item["spk"])

                    # 2. Input tanggal
                    _input_date(driver, global_data["tanggal"])

                    # 3. Input Actual Weight
                    _input_field(driver, "ActualWeight", item["weight"], "Weight")

                    # 4. Input CT
                    _input_field(driver, "ActualCT", item["ct"], "CT")

                    # 5. Validasi Outstanding Qty
                    outstanding = _get_outstanding_qty(driver)
                    if outstanding < float(item["pcs"]):
                        item["status"] = "outstanding"
                        item["note"] = f"Outstanding Qty ({outstanding}) < Target Pcs ({item['pcs']})"
                        print(f"   ⚠️  Outstanding: {outstanding} < {item['pcs']}")
                        input_success = True
                        break

                    # 6. Input PCS
                    _input_field(driver, "TotalPcs", item["pcs"], "PCS")

                    # 7. Input Cavity
                    _input_field(driver, "ActualCavity", item["cavity"], "Cavity")

                    # 8. Input Shift
                    _input_dropdown(driver, "Shift", global_data["shift"], "Shift")

                    # 9. Input Shift Head
                    _input_dropdown(driver, "ShiftHead", global_data["shift_head"], "Shift Head")

                    # 10. Input QC
                    _input_dropdown(driver, "QC", global_data["qc"], "QC")

                    # 11. Klik Next
                    _click_next(driver)
                    print(f"   ✅ Form utama selesai")

                    # 12. Input Downtime (jika ada)
                    downtimes = item.get("downtime", [])
                    for dt_idx, dt in enumerate(downtimes, 1):
                        try:
                            _input_downtime(driver, dt)
                            print(f"   ✅ Downtime {dt_idx} ditambahkan: {dt['reason']}")
                        except Exception as e:
                            log_error_detail = f"Downtime {dt_idx}: {str(e)}"
                            print(f"   ⚠️  Warning downtime: {log_error_detail}")
                            # Lanjut ke reject, jangan stop

                    # 13. Input Reject (jika ada)
                    rejects = item.get("reject", [])
                    for rj_idx, rj in enumerate(rejects, 1):
                        try:
                            _input_reject(driver, rj)
                            print(f"   ✅ Reject {rj_idx} ditambahkan: {rj['reason']}")
                        except Exception as e:
                            log_error_detail = f"Reject {rj_idx}: {str(e)}"
                            print(f"   ⚠️  Warning reject: {log_error_detail}")
                            # Lanjut submit, jangan stop

                    # 14. Submit form
                    _submit_form(driver)
                    print(f"   ✅ Form disubmit")

                    item["status"] = "selesai"
                    item["note"] = ""
                    input_success = True
                    completed += 1
                    print(f"   ✨ SPK {item['spk']} BERHASIL!")

                except TimeoutException as e:
                    error_type = "Timeout"
                    if "overlay" in str(e).lower():
                        error_msg = "Timeout: Overlay tidak hilang setelah 90 detik (kemungkinan website sedang sibuk)"
                    elif "select2" in str(e).lower():
                        error_msg = "Timeout: Dropdown SPK tidak responsif"
                    else:
                        error_msg = f"Timeout: Elemen halaman tidak responsif"
                    
                    if retry_count < max_retries:
                        print(f"   ⏱️  {error_msg} - Retry...")
                    else:
                        log_error(item, f"Gagal setelah {max_retries}x retry", error_msg)
                        failed += 1

                except NoSuchElementException as e:
                    error_msg = f"Elemen tidak ditemukan: {str(e)}"
                    if retry_count < max_retries:
                        print(f"   🔍 {error_msg} - Retry...")
                    else:
                        log_error(item, "Gagal: Struktur halaman tidak sesuai", error_msg)
                        failed += 1

                except ElementClickInterceptedException as e:
                    error_msg = "Elemen terhalangi (popup/overlay blokir)"
                    if retry_count < max_retries:
                        print(f"   🚧 {error_msg} - Retry...")
                    else:
                        log_error(item, "Gagal: Elemen terhalang popup", error_msg)
                        failed += 1

                except StaleElementReferenceException as e:
                    error_msg = "Element tidak valid (halaman berubah)"
                    if retry_count < max_retries:
                        print(f"   🔄 {error_msg} - Retry...")
                    else:
                        log_error(item, "Gagal: Halaman berubah saat input", error_msg)
                        failed += 1

                except WebDriverException as e:
                    error_msg = str(e)
                    if "net::ERR" in error_msg or "CloudFlare" in error_msg:
                        error_msg = "Network error / CloudFlare block - Website mungkin down"
                    elif "Chrome crashed" in error_msg:
                        error_msg = "Chrome crash"
                    
                    if retry_count < max_retries:
                        print(f"   ⚠️  {error_msg} - Retry...")
                    else:
                        log_error(item, f"Gagal setelah {max_retries}x retry", error_msg)
                        failed += 1

                except Exception as e:
                    error_msg = str(e)
                    error_trace = traceback.format_exc()
                    
                    if retry_count < max_retries:
                        print(f"   ⚠️  Unexpected error - Retry...")
                    else:
                        # Potong error jadi readable
                        error_short = error_msg[:100] if len(error_msg) > 100 else error_msg
                        log_error(item, f"Gagal setelah {max_retries}x retry", error_short)
                        failed += 1
                        print(f"   Stack trace: {error_trace[:200]}")

            # Save progress setiap item
            with open(data_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

        # ===== Summary =====
        print(f"\n{'='*60}")
        print(f"📊 AUTOMATION SELESAI")
        print(f"{'='*60}")
        print(f"✅ Berhasil: {completed}")
        print(f"❌ Gagal: {failed}")
        print(f"⏭️  Skipped: {skipped}")
        print(f"📌 Total: {len(inputs)}")
        print(f"{'='*60}\n")

        # Beri tau user data mana yang gagal
        failed_items = [item for item in inputs if item["status"] == "gagal"]
        if failed_items:
            print("⚠️  DATA YANG GAGAL:")
            for item in failed_items:
                print(f"  - SPK {item['spk']}: {item['note']}")
            print()

        # Save to history
        if save_to_history:
            try:
                metadata = data[0]
                input_data = data[1].get("input", [])
                run_id = save_to_history(metadata, input_data)
                if run_id:
                    print(f"✅ History saved: {run_id}")
            except Exception as e:
                print(f"⚠️  Warning: Could not save history: {str(e)}")

    except Exception as e:
        print(f"❌ CRITICAL ERROR: {str(e)}")
        print(traceback.format_exc())
    
    finally:
        # Cleanup
        if driver:
            try:
                driver.quit()
                print("✅ Browser ditutup")
            except:
                pass
        set_automation_running(False)

# ==================== HELPER FUNCTIONS ====================

def wait_for_overlay(driver, timeout=300, refresh_on_fail=False):
    """Tunggu overlay menghilang dengan timeout logic"""
    try:
        WebDriverWait(driver, timeout).until(
            EC.invisibility_of_element_located((By.ID, "overlay"))
        )
    except TimeoutException:
        if refresh_on_fail:
            print("   🔄 Overlay persisten, mencoba refresh...")
            driver.refresh()
            try:
                WebDriverWait(driver, timeout).until(
                    EC.invisibility_of_element_located((By.ID, "overlay"))
                )
            except TimeoutException:
                raise TimeoutException("Overlay masih ada setelah refresh")
        else:
            raise TimeoutException("Overlay tidak hilang setelah menunggu")

def _input_spk(driver, spk):
    """Input SPK dengan validasi"""
    try:
        spk_dropdown = WebDriverWait(driver, 30).until(
            EC.element_to_be_clickable((By.ID, "select2-RefSPKID-container"))
        )
        spk_dropdown.click()
        time.sleep(0.5)

        spk_input = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CLASS_NAME, "select2-search__field"))
        )
        spk_input.clear()
        spk_input.send_keys(spk)
        time.sleep(1)
        spk_input.send_keys(Keys.ENTER)
        
        time.sleep(2)  # Tunggu data load
    except Exception as e:
        raise Exception(f"Input SPK gagal: {str(e)}")

def _get_outstanding_qty(driver):
    """Ambil outstanding quantity"""
    try:
        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.ID, "OutstandingQty"))
        )
        
        outstanding_text = driver.execute_script(
            "return document.getElementById('OutstandingQty').value || document.getElementById('OutstandingQty').textContent;"
        )
        outstanding = float(str(outstanding_text).strip().replace(",", ""))
        return outstanding
    except Exception as e:
        raise Exception(f"Gagal ambil Outstanding Qty: {str(e)}")

def _input_date(driver, tanggal):
    """Input tanggal"""
    try:
        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.CLASS_NAME, "datepicker-only-init"))
        )
        driver.execute_script(f"document.querySelector('.datepicker-only-init').value = '{tanggal}'")
    except Exception as e:
        raise Exception(f"Input tanggal gagal: {str(e)}")

def _input_field(driver, field_id, value, field_name):
    """Input text field generik"""
    try:
        field = WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.ID, field_id))
        )
        field.clear()
        field.send_keys(str(value))
    except Exception as e:
        raise Exception(f"Input {field_name} gagal: {str(e)}")

def _input_dropdown(driver, dropdown_name, value, display_name):
    """Input dropdown select2"""
    try:
        dropdown = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.ID, f"select2-{dropdown_name}-container"))
        )
        dropdown.click()
        time.sleep(0.5)

        search_field = WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.CLASS_NAME, "select2-search__field"))
        )
        search_field.clear()
        search_field.send_keys(value)
        time.sleep(0.5)
        search_field.send_keys(Keys.ENTER)
        time.sleep(1)
    except Exception as e:
        raise Exception(f"Input {display_name} gagal: {str(e)}")

def _click_next(driver):
    """Klik tombol Next"""
    try:
        next_button = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, 'a[href="#next"]'))
        )
        next_button.click()
        time.sleep(2)
    except Exception as e:
        raise Exception(f"Klik Next gagal: {str(e)}")

def _input_downtime(driver, downtime):
    """Input downtime single item"""
    try:
        # Reason
        if downtime.get("reason"):
            reason_dropdown = WebDriverWait(driver, 20).until(
                EC.element_to_be_clickable((By.ID, "select2-DownTime-container"))
            )
            reason_dropdown.click()
            time.sleep(0.5)

            reason_input = WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.CLASS_NAME, "select2-search__field"))
            )
            reason_input.clear()
            reason_input.send_keys(downtime["reason"])
            time.sleep(0.5)
            reason_input.send_keys(Keys.ENTER)
            time.sleep(1)

        # Maintenance type
        if downtime.get("maintenanceDT"):
            mtc_dropdown = WebDriverWait(driver, 20).until(
                EC.element_to_be_clickable((By.ID, "select2-MaintenanceDownTime-container"))
            )
            mtc_dropdown.click()
            time.sleep(0.5)

            mtc_input = WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.CLASS_NAME, "select2-search__field"))
            )
            mtc_input.clear()
            mtc_input.send_keys(downtime["maintenanceDT"])
            time.sleep(0.5)
            mtc_input.send_keys(Keys.ENTER)
            time.sleep(1)

        # Time
        if downtime.get("time"):
            time_field = WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.NAME, "NumberDownTime"))
            )
            time_field.clear()
            time_field.send_keys(str(downtime["time"]))

        # Note
        if downtime.get("note"):
            note_field = WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.ID, "DowntimeNote"))
            )
            note_field.clear()
            note_field.send_keys(downtime["note"])

        # Add
        add_button = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.ID, "addDT"))
        )
        add_button.click()
        time.sleep(1)
    except Exception as e:
        raise Exception(f"Input downtime gagal: {str(e)}")

def _input_reject(driver, reject):
    """Input reject single item"""
    try:
        # Reason
        if reject.get("reason"):
            reject_dropdown = WebDriverWait(driver, 20).until(
                EC.element_to_be_clickable((By.ID, "select2-InjectionReject-container"))
            )
            reject_dropdown.click()
            time.sleep(0.5)

            reject_input = WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.CLASS_NAME, "select2-search__field"))
            )
            reject_input.clear()
            reject_input.send_keys(reject["reason"])
            time.sleep(0.5)
            reject_input.send_keys(Keys.ENTER)
            time.sleep(1)

        # Weight
        if reject.get("weight"):
            weight_field = WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.ID, "InjectionRejectWeight"))
            )
            weight_field.clear()
            weight_field.send_keys(str(reject["weight"]))

        # Note
        if reject.get("note"):
            note_field = WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.ID, "RejectNoteInjection"))
            )
            note_field.clear()
            note_field.send_keys(reject["note"])

        # Add
        add_button = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.ID, "addIR"))
        )
        add_button.click()
        time.sleep(1)
    except Exception as e:
        raise Exception(f"Input reject gagal: {str(e)}")

def _submit_form(driver):
    """Submit form"""
    try:
        submit_button = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.ID, "SaveAndReinput"))
        )
        submit_button.click()
        time.sleep(2)
    except Exception as e:
        raise Exception(f"Submit form gagal: {str(e)}")