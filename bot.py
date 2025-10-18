import os
import sys
import time
import re
import json
import hmac
import hashlib
import secrets
import base64
import getpass
import platform
import uuid
from typing import Any, Dict, Optional, Tuple

# Optional dependencies for matching
try:
    from fuzzywuzzy import process as fuzz_process  # type: ignore
except Exception:
    try:
        from thefuzz import process as fuzz_process  # type: ignore
    except Exception:
        fuzz_process = None  # Fallback implemented below

try:
    import pyperclip  # type: ignore
except Exception:
    pyperclip = None  # User will need to install dependencies

try:
    from selenium import webdriver  # type: ignore
    from selenium.webdriver.common.by import By  # type: ignore
    from selenium.webdriver.support.ui import Select, WebDriverWait  # type: ignore
    from selenium.webdriver.support import expected_conditions as EC  # type: ignore
    from selenium.webdriver.chrome.options import Options  # type: ignore
    from selenium.webdriver.chrome.service import Service  # type: ignore
    from webdriver_manager.chrome import ChromeDriverManager  # type: ignore
except Exception:
    webdriver = None


class TrialManager:
    """Manages a 7-use trial with basic anti-tamper and anti-copy measures."""

    def __init__(self) -> None:
        self.max_trial_orders: int = 7
        self.developer_password: str = "DEV_RESET_2025"  # Change this before distribution
        self.app_version: str = "1.0.0"
        # Change this secret before distribution (keep private)
        self._secret_key: bytes = b"CHANGE_THIS_SECRET_KEY_2025"

        self._main_file: str = os.path.join(os.getcwd(), "trial_data.json")
        self._user_file: str = self._get_user_trial_path()
        self._shadow_file: str = self._get_user_shadow_path()

    # ---------------------------- Machine fingerprint ----------------------------
    def _read_machine_id(self) -> str:
        paths = ["/etc/machine-id", "/var/lib/dbus/machine-id"]
        for path in paths:
            try:
                if os.path.exists(path):
                    with open(path, "r", encoding="utf-8", errors="ignore") as f:
                        val = f.read().strip()
                        if val:
                            return val
            except Exception:
                continue
        return "unknown-machine-id"

    def _get_fingerprint_components(self) -> Dict[str, str]:
        components = {
            "username": getpass.getuser(),
            "home": os.path.expanduser("~"),
            "node": platform.node(),
            "system": platform.system(),
            "release": platform.release(),
            "mac": str(uuid.getnode()),
            "machine_id": self._read_machine_id(),
        }
        return components

    def get_user_id(self) -> str:
        try:
            parts = self._get_fingerprint_components()
            packed = json.dumps(parts, sort_keys=True, separators=(",", ":")).encode()
            return hashlib.sha256(packed).hexdigest()[:12]
        except Exception:
            return "unknown_user"

    # ---------------------------- Trial storage paths ----------------------------
    def _get_user_trial_path(self) -> str:
        home = os.path.expanduser("~")
        if platform.system() == "Windows":
            base = os.getenv("APPDATA", os.path.join(home, "AppData", "Roaming"))
            return os.path.join(base, "AutoOrderBot", "trial_data.json")
        elif platform.system() == "Darwin":
            return os.path.join(home, "Library", "Application Support", "AutoOrderBot", "trial_data.json")
        else:  # Linux and others
            return os.path.join(home, ".local", "share", "auto_order_bot", "trial_data.json")

    def _get_user_shadow_path(self) -> str:
        home = os.path.expanduser("~")
        if platform.system() == "Windows":
            base = os.getenv("LOCALAPPDATA", os.path.join(home, "AppData", "Local"))
            return os.path.join(base, "AutoOrderBot", "trial.shadow")
        elif platform.system() == "Darwin":
            return os.path.join(home, "Library", "Caches", "AutoOrderBot", "trial.shadow")
        else:
            return os.path.join(home, ".cache", "auto_order_bot", "trial.shadow")

    # ---------------------------- Signature helpers ----------------------------
    def _compute_signature(self, data: Dict[str, Any]) -> str:
        # Only sign stable, meaningful fields
        signed_fields = {
            "user_id": data.get("user_id", ""),
            "orders_used": int(data.get("orders_used", 0)),
            "created_at": int(data.get("created_at", 0)),
            "salt": str(data.get("salt", "")),
            "version": str(data.get("version", "")),
        }
        payload = json.dumps(signed_fields, sort_keys=True, separators=(",", ":")).encode()
        digest = hmac.new(self._secret_key, payload, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).decode().rstrip("=")

    def _validate_data(self, data: Dict[str, Any], current_user_id: str) -> bool:
        try:
            # Presence checks
            required_keys = [
                "user_id",
                "orders_used",
                "created_at",
                "salt",
                "version",
                "signature",
            ]
            if not all(k in data for k in required_keys):
                return False

            # User binding
            if str(data.get("user_id")) != current_user_id:
                return False

            # Time sanity
            now = int(time.time())
            created_at = int(data.get("created_at", 0))
            if created_at > now + 300:  # more than 5 minutes in the future
                return False

            # Range sanity
            orders_used = int(data.get("orders_used", 0))
            if orders_used < 0 or orders_used > self.max_trial_orders + 50:
                return False

            # Signature
            expected = self._compute_signature(data)
            actual = str(data.get("signature", ""))
            if not hmac.compare_digest(expected, actual):
                return False

            return True
        except Exception:
            return False

    # ---------------------------- File IO helpers ----------------------------
    def _safe_read_json(self, path: str) -> Optional[Dict[str, Any]]:
        try:
            if not os.path.exists(path):
                return None
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    def _atomic_write(self, path: str, data: Dict[str, Any]) -> None:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
        except Exception:
            pass
        payload = json.dumps(data, ensure_ascii=False, indent=2)
        tmp_path = f"{path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(payload)
        os.replace(tmp_path, path)

    def _new_state(self, user_id: str) -> Dict[str, Any]:
        state = {
            "user_id": user_id,
            "orders_used": 0,
            "created_at": int(time.time()),
            "salt": secrets.token_hex(8),
            "version": self.app_version,
        }
        state["signature"] = self._compute_signature(state)
        return state

    def _sync_and_save(self, state: Dict[str, Any]) -> Dict[str, Any]:
        # Recompute signature on save
        state["signature"] = self._compute_signature(state)
        for path in [self._main_file, self._user_file, self._shadow_file]:
            try:
                self._atomic_write(path, state)
            except Exception:
                pass
        return state

    def load_trial_state(self) -> Dict[str, Any]:
        current_user_id = self.get_user_id()
        candidates = []
        for path in [self._main_file, self._user_file, self._shadow_file]:
            data = self._safe_read_json(path)
            if data and self._validate_data(data, current_user_id):
                candidates.append(data)

        if not candidates:
            # Create new and persist everywhere
            new_state = self._new_state(current_user_id)
            return self._sync_and_save(new_state)

        # Choose the most restrictive: the MAX orders_used across valid stores
        chosen = max(candidates, key=lambda d: int(d.get("orders_used", 0)))

        # Write back chosen to all locations (heals tampered copies or copied fresh files)
        return self._sync_and_save(chosen)

    def check_trial(self) -> bool:
        state = self.load_trial_state()
        used = int(state.get("orders_used", 0))
        remaining = max(0, self.max_trial_orders - used)
        print(f"\U0001F3AF BẢN TRIAL: {remaining}/{self.max_trial_orders} lượt còn lại")

        if used >= self.max_trial_orders:
            print("\n\U0001F6D1 HẾT LƯỢT DÙNG THỬ!")
            print("=" * 40)
            print("\U0001F4B3 LIÊN HỆ MUA BẢN FULL:")
            print("\U0001F4DE Phone: 0900-123-456")
            print("\U0001F4E7 Email: contact@yourcompany.com")
            print("\U0001F4AC Facebook: fb.com/yourpage")
            print("\U0001F4B0 Giá: 1.500.000 VND")
            print("=" * 40)
            return False
        return True

    def increment_usage(self) -> None:
        state = self.load_trial_state()
        used = int(state.get("orders_used", 0))
        if used >= self.max_trial_orders:
            # Already exhausted; keep state consistent
            self._sync_and_save(state)
            print("\U0001F6D1 Đã hết lượt trial.")
            return
        state["orders_used"] = used + 1
        remaining = max(0, self.max_trial_orders - state["orders_used"])
        self._sync_and_save(state)
        print(f"\U0001F4CA Đã dùng: {state['orders_used']}/{self.max_trial_orders} | Còn lại: {remaining}")

    def reset_trial(self, password: str) -> bool:
        if password == self.developer_password:
            new_state = self._new_state(self.get_user_id())
            self._sync_and_save(new_state)
            print("✅ Đã reset trial về 0 lượt")
            return True
        print("❌ Password reset không đúng")
        return False

    def show_status(self) -> None:
        state = self.load_trial_state()
        used = int(state.get("orders_used", 0))
        remaining = max(0, self.max_trial_orders - used)
        print(f"\U0001F4CA TRIAL STATUS: {used}/{self.max_trial_orders} lượt đã dùng")
        print(f"\U0001F3AF Còn lại: {remaining} lượt")
        print(f"\U0001F194 User ID: {state.get('user_id')}")


# ---------------------------- Matching helpers ----------------------------

def _basic_similarity(a: str, b: str) -> int:
    a = a.lower().strip()
    b = b.lower().strip()
    if not a or not b:
        return 0
    # simple token overlap
    a_tokens = set(re.split(r"\W+", a))
    b_tokens = set(re.split(r"\W+", b))
    if not a_tokens or not b_tokens:
        return 0
    overlap = len(a_tokens & b_tokens)
    total = len(a_tokens | b_tokens)
    return int(100 * overlap / total) if total else 0


def smart_fuzzy_match(target: str, options: list, field_name: str = "") -> Optional[str]:
    if not target or not options:
        return None

    def processor(x: str) -> str:
        return (
            x.lower()
            .replace(" ", "")
            .replace("-", "")
            .replace(".", "")
            .replace("city", "")
            .replace("brgy", "")
            .replace("barangay", "")
            .strip()
        )

    try:
        if fuzz_process is not None:
            processed_options = [processor(opt) for opt in options]
            best, score = fuzz_process.extractOne(processor(target), processed_options)
            # Map back to original
            for opt in options:
                if processor(opt) == best:
                    match = opt
                    break
            else:
                match = None
            if score >= 75 and match:
                print(f"\U0001F3AF Fuzzy {field_name}: '{target}' → '{match}' (Score: {score}%)")
                return match
            print(f"⚠️ Fuzzy score quá thấp: {score}%")
            return None
        else:
            # Fallback basic similarity
            scores = [(opt, _basic_similarity(target, opt)) for opt in options]
            scores.sort(key=lambda x: x[1], reverse=True)
            if scores and scores[0][1] >= 60:
                print(
                    f"\U0001F3AF Fuzzy {field_name}: '{target}' → '{scores[0][0]}' (Score: {scores[0][1]}%)"
                )
                return scores[0][0]
            return None
    except Exception:
        return None


def find_exact_match(target: str, options: list, field_name: str = "") -> Optional[str]:
    if not target or not options:
        return None

    target_lower = target.lower().strip()
    print(f"🔍 Đang tìm CHÍNH XÁC {field_name}: '{target}'")

    roman_to_number = {
        "i": "1",
        "ii": "2",
        "iii": "3",
        "iv": "4",
        "v": "5",
        "vi": "6",
        "vii": "7",
        "viii": "8",
        "ix": "9",
        "x": "10",
    }
    number_to_roman = {v: k for k, v in roman_to_number.items()}

    for option in options:
        if option.lower() == target_lower:
            print(f"✅ Tìm thấy CHÍNH XÁC: {option}")
            return option

    clean_target = target_lower.replace(" ", "-")
    for option in options:
        if option.lower() == clean_target:
            print(f"✅ Tìm thấy SAU CHUẨN HÓA: {option}")
            return option

    if field_name == "BARANGAY":
        words = target_lower.split()
        if len(words) >= 2:
            name_part = " ".join(words[:-1])
            number_part = words[-1]
            matching_options = [opt for opt in options if name_part in opt.lower()]
            if matching_options:
                converted = None
                if number_part in number_to_roman:
                    converted = number_to_roman[number_part]
                elif number_part in roman_to_number:
                    converted = roman_to_number[number_part]
                if converted:
                    target_with_converted = f"{name_part} {converted}"
                    for option in matching_options:
                        if target_with_converted in option.lower():
                            print(f"✅ VỚI SỐ LA MÃ CHUYỂN ĐỔI: {option}")
                            return option

    for option in options:
        if "-" in option:
            parts = option.lower().split("-", 1)
            if len(parts) > 1:
                suffix = parts[1]
                if target_lower == suffix or target_lower.replace(" ", "-") == suffix:
                    print(f"✅ PHẦN SAU GẠCH: {option}")
                    return option

    for option in options:
        if target_lower in option.lower():
            print(f"✅ CHỨA TỪ KHÓA: {option}")
            return option

    print(f"❌ KHÔNG TÌM THẤY CHÍNH XÁC: '{target}'")
    return smart_fuzzy_match(target, options, field_name)


def find_smart_match(target: str, options: list, field_name: str = "") -> Optional[str]:
    if not target or not options:
        return None

    target_lower = target.lower().strip()
    print(f"🔍 Đang tìm THÔNG MINH {field_name}: '{target}'")

    input_words = [word for word in target_lower.split() if len(word) > 2]

    best_match: Optional[str] = None
    best_score = 0
    for option in options:
        option_lower = option.lower()
        score = 0
        for word in input_words:
            if word in option_lower:
                score += 1
                if word == "rosario":
                    score += 2
        if score > 0 and score > best_score:
            best_score = score
            best_match = option

    if best_match:
        print(f"✅ Tìm thấy THÔNG MINH: '{best_match}' (khớp {best_score} từ)")
        return best_match

    return smart_fuzzy_match(target, options, field_name)


# ---------------------------- Parsing helpers ----------------------------

def extract_combo_number(combo_text: str) -> str:
    combo_text = combo_text.lower().strip()
    buy_match = re.search(r"buy\s*(\d+)", combo_text)
    get_match = re.search(r"(\d+)\s*get\s*\1", combo_text)
    if buy_match:
        return buy_match.group(1)
    if get_match:
        return get_match.group(1)
    numbers = re.findall(r"\d+", combo_text)
    if numbers:
        return numbers[0]
    return "5"


def parse_clipboard_content(text: str) -> Dict[str, str]:
    lines = text.strip().split("\n")
    customer_data: Dict[str, str] = {}
    for line in lines:
        if ":" in line:
            key, value = line.split(":", 1)
            key = key.strip().lower()
            value = value.strip()
            if "name" in key:
                customer_data["name"] = value
            elif "phone" in key:
                customer_data["phone"] = re.sub(r"[^0-9]", "", value)
            elif "address" in key and "landmark" not in key:
                customer_data["address"] = value
            elif "combo" in key:
                customer_data["combo"] = extract_combo_number(value)
            elif "province" in key:
                # Normalize NCR / National Capital Region
                if value.strip().lower() in {"ncr", "national capital region", "metro manila"}:
                    customer_data["province"] = "Metro Manila"
                else:
                    customer_data["province"] = value
            elif "city" in key:
                customer_data["city"] = value
            elif "barangay" in key:
                customer_data["barangay"] = value
            elif "landmark" in key:
                customer_data["landmark"] = value
    return customer_data


# ---------------------------- Selenium automation ----------------------------

def fill_customer_info(customer_data: Dict[str, str]) -> bool:
    print("\n🤖 BOT ĐANG KHỞI ĐỘNG...")

    if webdriver is None:
        print("❌ Selenium/webdriver not installed. Please install requirements and try again.")
        return False

    chrome_options = Options()
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")

    try:
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=chrome_options)
        wait = WebDriverWait(driver, 20)

        print("🌐 ĐANG MỞ LANDING PAGE...")
        driver.get("https://www.smarttip.asia/stainlessfast")
        time.sleep(3)

        print("\n📋 THÔNG TIN NHẬN ĐƯỢC:")
        for key, value in customer_data.items():
            print(f"  {key}: {value}")

        name_input = wait.until(EC.presence_of_element_located((By.NAME, "full_name")))
        name_input.clear()
        name_input.send_keys(customer_data.get("name", ""))
        print(f"✅ TÊN: {customer_data.get('name', '')}")

        phone_input = driver.find_element(By.NAME, "phone_number")
        phone_input.clear()
        phone_input.send_keys(customer_data.get("phone", ""))
        print(f"✅ SĐT: {customer_data.get('phone', '')}")

        address_input = driver.find_element(By.NAME, "address")
        address_input.clear()
        address_input.send_keys(customer_data.get("address", ""))
        print(f"✅ ĐỊA CHỈ: {customer_data.get('address', '')}")

        combo_number = customer_data.get("combo", "5")
        combo_info = {
            "10": "Buy 10 get 10",
            "9": "Buy 9 get 9",
            "7": "Buy 7 get 7",
            "5": "Buy 5 get 5",
        }
        combo_text = combo_info.get(combo_number, "Buy 5 get 5")
        selectors = [
            f"//*[contains(text(), '{combo_text}')]",
            f"//*[contains(text(), '{combo_number}')]",
        ]
        combo_selected = False
        for selector in selectors:
            try:
                element = driver.find_element(By.XPATH, selector)
                element.click()
                print(f"✅ COMBO: {combo_text}")
                combo_selected = True
                break
            except Exception:
                continue
        if not combo_selected:
            print("⚠️ Không chọn được combo, sử dụng mặc định")

        selects = driver.find_elements(By.TAG_NAME, "select")

        if len(selects) >= 1:
            province_select = Select(selects[0])
            province_options = [opt.text for opt in province_select.options if opt.text.strip()]
            exact_province = find_exact_match(customer_data.get("province", ""), province_options, "PROVINCE")
            if exact_province:
                province_select.select_by_visible_text(exact_province)
                print(f"✅ PROVINCE: {exact_province}")
                time.sleep(2)
            else:
                print(f"🔴 KHÔNG TÌM THẤY CHÍNH XÁC: '{customer_data.get('province', '')}'")
                smart_province = find_smart_match(customer_data.get("province", ""), province_options, "PROVINCE")
                if smart_province:
                    province_select.select_by_visible_text(smart_province)
                    print(f"✅ CHỌN PROVINCE THÔNG MINH: {smart_province}")
                    time.sleep(2)

        if len(selects) >= 2:
            city_select = Select(selects[1])
            city_options = [opt.text for opt in city_select.options if opt.text.strip()]
            exact_city = find_exact_match(customer_data.get("city", ""), city_options, "CITY")
            if exact_city:
                city_select.select_by_visible_text(exact_city)
                print(f"✅ CITY: {exact_city}")
                time.sleep(3)
            else:
                print(f"🔴 KHÔNG TÌM THẤY CHÍNH XÁC: '{customer_data.get('city', '')}'")
                smart_city = find_smart_match(customer_data.get("city", ""), city_options, "CITY")
                if smart_city:
                    city_select.select_by_visible_text(smart_city)
                    print(f"✅ CHỌN CITY THÔNG MINH: {smart_city}")
                    time.sleep(3)

        if len(selects) >= 3:
            barangay_select = Select(selects[2])
            barangay_options = [opt.text for opt in barangay_select.options if opt.text.strip()]
            exact_barangay = find_exact_match(customer_data.get("barangay", ""), barangay_options, "BARANGAY")
            if exact_barangay:
                barangay_select.select_by_visible_text(exact_barangay)
                print(f"✅ BARANGAY: {exact_barangay}")
            else:
                print(f"🔴 KHÔNG TÌM THẤY CHÍNH XÁC: '{customer_data.get('barangay', '')}'")
                smart_barangay = find_smart_match(customer_data.get("barangay", ""), barangay_options, "BARANGAY")
                if smart_barangay:
                    barangay_select.select_by_visible_text(smart_barangay)
                    print(f"✅ CHỌN BARANGAY THÔNG MINH: {smart_barangay}")

        landmark_value = customer_data.get("landmark", "")
        if landmark_value and landmark_value.lower() != "none":
            try:
                landmark_input = driver.find_element(By.NAME, "LANDMARKOFLOCATION")
                landmark_input.clear()
                landmark_input.send_keys(landmark_value)
                print(f"✅ LANDMARK: {landmark_value}")
            except Exception as e:
                print(f"⚠️ Không thể điền landmark: {e}")

        print("\n🎉 HOÀN TẤT! FORM ĐÃ ĐƯỢC ĐIỀN!")
        print("👉 BÂY GIỜ BẠN HÃY ẤN NÚT 'ORDER NOW'")
        print("💡 SAU KHI ORDER XONG, ẤN ENTER ĐỂ ĐÓNG TRÌNH DUYỆT")

        input("⏳ Ấn Enter để đóng bot...")
        print("👋 ĐÓNG TRÌNH DUYỆT...")
        driver.quit()
        return True

    except Exception as e:
        print(f"❌ LỖI: {e}")
        try:
            driver.quit()
        except Exception:
            pass
        return False


# ---------------------------- Auto listen mode ----------------------------

def auto_listen_mode() -> None:
    trial_manager = TrialManager()
    if pyperclip is None:
        print("❌ pyperclip not installed. Please install requirements and try again.")
        return

    print("🎯 BOT ĐANG CHẠY CHẾ ĐỘ TỰ ĐỘNG...")
    print("📋 Đang lắng nghe clipboard...")
    last_content = ""
    try:
        while True:
            if not trial_manager.check_trial():
                print("🛑 Hết lượt trial, dừng auto mode...")
                break

            clipboard_content = pyperclip.paste() if pyperclip else ""
            current_content = clipboard_content.strip() if clipboard_content else ""

            if (
                current_content
                and current_content != last_content
                and current_content.startswith("- Name:")
                and "- Phone:" in current_content
                and "- Province:" in current_content
            ):
                print("\n" + "=" * 50)
                print("🔄 PHÁT HIỆN THÔNG TIN MỚI TỪ EXTENSION!")
                print("=" * 50)

                trial_manager.increment_usage()

                customer_data = parse_clipboard_content(current_content)
                if customer_data:
                    print("🤖 TỰ ĐỘNG CHẠY BOT...")
                    success = fill_customer_info(customer_data)
                    if not success:
                        print("⚠️ Bot chạy không thành công, nhưng vẫn tính 1 lượt")

                last_content = current_content
                print("\n📋 Tiếp tục lắng nghe clipboard...")

            time.sleep(2)

    except KeyboardInterrupt:
        print("\n\n🛑 DỪNG BOT TỰ ĐỘNG")
        print("👋 Tạm biệt!")
    except Exception as e:
        print(f"❌ Lỗi trong auto mode: {e}")


# ---------------------------- Entry point ----------------------------

def print_help() -> None:
    print("🚀 CÁCH SỬ DỤNG:")
    print("  python3 bot.py              - Chế độ manual")
    print("  python3 bot.py --auto       - Chế độ tự động")
    print("  python3 bot.py --status     - Kiểm tra trial")
    print("  python3 bot.py --reset PASS - Reset trial (developer)")
    print("  python3 bot.py --help       - Hiển thị trợ giúp")


if __name__ == "__main__":
    print("=" * 50)
    print("🤖 AUTO ORDER BOT - PROFESSIONAL EDITION")
    print("=" * 50)

    trial_manager = TrialManager()

    if len(sys.argv) > 1:
        cmd = sys.argv[1].strip().lower()
        if cmd == "--reset":
            if len(sys.argv) > 2:
                trial_manager.reset_trial(sys.argv[2])
            else:
                print("❌ Usage: python3 bot.py --reset YOUR_PASSWORD")
            sys.exit(0)
        elif cmd == "--status":
            trial_manager.show_status()
            sys.exit(0)
        elif cmd == "--help":
            print_help()
            sys.exit(0)
        elif cmd == "--auto":
            if not trial_manager.check_trial():
                input("⏳ Ấn Enter để thoát...")
                sys.exit(0)
            print("🎯 Chế độ: AUTO LISTEN")
            auto_listen_mode()
            sys.exit(0)

    # Manual mode
    if not trial_manager.check_trial():
        input("⏳ Ấn Enter để thoát...")
        sys.exit(0)

    print("🎯 Chế độ: MANUAL (chạy với --auto để tự động)")
    print("\n📋 Hướng dẫn:")
    print("1. Mở Chrome Extension → Analyze → Copy for Python Bot")
    print("2. Quay lại đây ấn Enter để chạy")
    print("\n🚀 Để chạy TỰ ĐỘNG: python3 bot.py --auto")

    input("\n⏳ Ấn Enter để bắt đầu...")

    if pyperclip is None:
        print("❌ pyperclip not installed. Please install requirements and try again.")
        sys.exit(1)

    clipboard_content = (pyperclip.paste().strip() if pyperclip else "")

    if clipboard_content and clipboard_content.startswith("- Name:"):
        print("📋 Đã nhận thông tin từ clipboard!")
        trial_manager.increment_usage()
        customer_data = parse_clipboard_content(clipboard_content)
        fill_customer_info(customer_data)
    else:
        print("❌ Không tìm thấy thông tin hợp lệ trong clipboard!")
        print("💡 Hãy copy từ extension trước khi chạy bot.")
