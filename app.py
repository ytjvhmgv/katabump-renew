#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import time
import shutil
import subprocess
import requests
from seleniumbase import SB

# 从环境变量获取账号密码和 TG 配置
EMAIL        = os.environ.get("KATABUMP_EMAIL") or ""    # 登录邮箱
PASSWORD     = os.environ.get("KATABUMP_PASSWORD") or "" # 账号密码
TG_CHAT_ID   = os.environ.get("TG_CHAT_ID") or ""        # tg通知 chat id(可选)
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN") or ""      # tg通知bot token(可选)

BASE_URL = "https://dashboard.katabump.com"  # 网站链接

#  Telegram 推送模块
def send_tg_message(status_icon, status_text, time_left=""):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("ℹ️ 未配置 TG_BOT_TOKEN 或 TG_CHAT_ID，跳过 Telegram 推送。")
        return

    # 获取北京时间 (UTC+8)
    local_time = time.gmtime(time.time() + 8 * 3600)
    current_time_str = time.strftime("%Y-%m-%d %H:%M:%S", local_time)

    # 邮箱脱敏：保留用户名前2位和后2位，中间用****代替
    if '@' in EMAIL:
        name, domain = EMAIL.split('@', 1)
        if len(name) > 4:
            masked_email = f"{name[:2]}****{name[-2:]}@{domain}"
        else:
            masked_email = f"{name}@{domain}"
    else:
        masked_email = EMAIL[:2] + '****'

    text = (
        f"🇫🇷 katabump 续期通知\n\n"
        f"{status_icon} {status_text}\n"
        f"👤 续期账户: {masked_email}\n"
        f"⏱️ 续期时间: {current_time_str}"
    )

    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TG_CHAT_ID,
        "text": text
    }
    
    try:
        r = requests.post(url, json=payload, timeout=10)
        if r.status_code == 200:
            print("📩 Telegram 通知发送成功！")
        else:
            print(f"⚠️ Telegram 通知发送失败: {r.text}")
    except Exception as e:
        print(f"⚠️ Telegram 通知发送异常: {e}")

#  页面注入脚本
_EXPAND_JS = """
(function() {
    var ts = document.querySelector('input[name="cf-turnstile-response"]');
    if (!ts) return 'no-turnstile';
    var el = ts;
    for (var i = 0; i < 20; i++) {
        el = el.parentElement;
        if (!el) break;
        var s = window.getComputedStyle(el);
        if (s.overflow === 'hidden' || s.overflowX === 'hidden' || s.overflowY === 'hidden')
            el.style.overflow = 'visible';
        el.style.minWidth = 'max-content';
    }
    document.querySelectorAll('iframe').forEach(function(f){
        if (f.src && f.src.includes('challenges.cloudflare.com')) {
            f.style.width = '300px'; f.style.height = '65px';
            f.style.minWidth = '300px';
            f.style.visibility = 'visible'; f.style.opacity = '1';
        }
    });
    return 'done';
})()
"""

_EXISTS_JS = """
(function(){
    return document.querySelector('input[name="cf-turnstile-response"]') !== null;
})()
"""

_SOLVED_JS = """
(function(){
    var i = document.querySelector('input[name="cf-turnstile-response"]');
    return !!(i && i.value && i.value.length > 20);
})()
"""

_WININFO_JS = """
(function(){
    return {
        sx: window.screenX || 0,
        sy: window.screenY || 0,
        oh: window.outerHeight,
        ih: window.innerHeight
    };
})()
"""

# ===== 自动续期相关 =====

# 在模态框内查找 iframe 并展开，返回点击坐标
_ALTCHA_EXPAND_JS = """
(function() {
    var modal = document.querySelector('div.modal.show') || document;
    var iframes = modal.querySelectorAll('iframe');
    for (var i = 0; i < iframes.length; i++) {
        var r = iframes[i].getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
            iframes[i].style.width  = '300px';
            iframes[i].style.height = '150px';
            iframes[i].style.minWidth  = '300px';
            iframes[i].style.minHeight = '150px';
            iframes[i].style.visibility = 'visible';
            iframes[i].style.opacity = '1';
            var el = iframes[i];
            for (var j = 0; j < 10; j++) {
                el = el.parentElement;
                if (!el) break;
                el.style.overflow = 'visible';
            }
            var r2 = iframes[i].getBoundingClientRect();
            return { cx: Math.round(r2.x + 30), cy: Math.round(r2.y + r2.height / 2) };
        }
    }
    return null;
})()
"""

# 检测 ALTCHA 是否已验证通过
_ALTCHA_SOLVED_JS = """
(function(){
    var modal = document.querySelector('div.modal.show') || document;
    // hidden input 有值
    var inputs = modal.querySelectorAll('input[type="hidden"]');
    for (var i = 0; i < inputs.length; i++) {
        var n = (inputs[i].name || '').toLowerCase();
        if ((n.includes('altcha') || n.includes('captcha')) &&
            inputs[i].value && inputs[i].value.length > 20) return true;
    }
    // checkbox 变为 disabled
    var cbs = modal.querySelectorAll('input[type="checkbox"]');
    for (var j = 0; j < cbs.length; j++) {
        if (cbs[j].disabled) return true;
    }
    // widget data-state 属性
    var w = modal.querySelector('[data-state="verified"],.altcha--verified,.altcha-verified');
    if (w) return true;
    return false;
})()
"""

#  底层输入工具
def js_fill_input(sb, selector: str, text: str):
    safe_text = text.replace('\\', '\\\\').replace('"', '\\"')
    sb.execute_script(f"""
    (function(){{
        var el = document.querySelector('{selector}');
        if (!el) return;
        var nativeInputValueSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
        if (nativeInputValueSetter) {{
            nativeInputValueSetter.call(el, "{safe_text}");
        }} else {{
            el.value = "{safe_text}";
        }}
        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
        el.dispatchEvent(new Event('change', {{ bubbles: true }}));
    }})()
    """)

def _activate_window():
    for cls in ["chrome", "chromium", "Chromium", "Chrome", "google-chrome"]:
        try:
            r = subprocess.run(["xdotool", "search", "--onlyvisible", "--class", cls], capture_output=True, text=True, timeout=3)
            wids = [w for w in r.stdout.strip().split("\n") if w.strip()]
            if wids:
                subprocess.run(["xdotool", "windowactivate", "--sync", wids[0]], timeout=3, stderr=subprocess.DEVNULL)
                time.sleep(0.2)
                return
        except Exception:
            pass
    try:
        subprocess.run(["xdotool", "getactivewindow", "windowactivate"], timeout=3, stderr=subprocess.DEVNULL)
    except Exception:
        pass

# def _xdotool_click(x: int, y: int):
#     _activate_window()
#     try:
#         subprocess.run(["xdotool", "mousemove", "--sync", str(x), str(y)], timeout=3, stderr=subprocess.DEVNULL)
#         time.sleep(0.15)
#         subprocess.run(["xdotool", "click", "1"], timeout=2, stderr=subprocess.DEVNULL)
#     except Exception:
#         os.system(f"xdotool mousemove {x} {y} click 1 2>/dev/null")

#  人机验证处理（使用 SeleniumBase 内置 uc_gui_click_captcha）

def read_turnstile_token(sb) -> str:
    """读取页面当前的 cf-turnstile-response。令牌只由 Turnstile 组件写入。"""
    try:
        value = sb.execute_script(
            """
            var field = document.querySelector('input[name="cf-turnstile-response"]');
            return (field && field.value) ? field.value : "";
            """
        )
        return value or ""
    except Exception:
        return ""


def wait_for_turnstile_token(sb, timeout=20, label="等待") -> str:
    """实时观察令牌长度。只打印长度，避免把可用令牌写进日志。"""
    print(f"⏳ {label} cf-turnstile-response ...")
    last_len = None
    deadline = time.time() + timeout
    while time.time() < deadline:
        token = read_turnstile_token(sb)
        if len(token) != last_len:
            last_len = len(token)
            print(f"📡 当前令牌长度: {last_len}")
        if len(token) > 100:
            print("✅ Turnstile 已把令牌写入表单")
            return token
        time.sleep(0.5)
    print("❌ 超时，cf-turnstile-response 仍没有有效令牌")
    return ""


def handle_turnstile(sb) -> bool:
    print("🔍 处理 Cloudflare Turnstile 验证...")
    if wait_for_turnstile_token(sb, timeout=12, label="先等待自动通过"):
        return True

    print("🖱️ 没有自动通过，断开调试连接后只点击一次...")
    _activate_window()
    try:
        sb.disconnect()
    except Exception as e:
        print(f"⚠️ 断开浏览器调试连接失败: {e}")
    time.sleep(1)
    try:
        sb.uc_gui_click_captcha()
    except Exception as e:
        print(f"⚠️ 点击验证框失败: {e}")
    time.sleep(8)
    try:
        sb.reconnect(2)
    except Exception as e:
        print(f"⚠️ 重新连接浏览器失败: {e}")
        return False
    return bool(wait_for_turnstile_token(sb, timeout=12, label="点击后继续读取"))


def login(sb) -> bool:
    print(f"🌐 打开登录页面: {BASE_URL}/auth/login")
    sb.uc_open_with_reconnect(BASE_URL + "/auth/login", reconnect_time=8)
    time.sleep(3)

    print("⏳ 等待登录表单...")
    try:
        sb.wait_for_element("#email", timeout=30)
    except Exception:
        print("❌ 页面未加载出登录表单")
        print(f"  当前 URL: {sb.get_current_url()}")
        print(f"  当前标题: {sb.get_title() or ''}")
        sb.save_screenshot("login_load_fail.png")
        return False

    print("🍪 关闭可能的 Cookie 弹窗...")
    try:
        for btn in sb.find_elements("button"):
            if "Accept" in (btn.text or ""):
                btn.click()
                time.sleep(0.5)
                break
    except Exception:
        pass

    print("📧 填写邮箱...")
    sb.type("#email", EMAIL)
    time.sleep(0.3)
    print("🔑 填写密码...")
    sb.type("#password", PASSWORD)
    time.sleep(1)

    if not handle_turnstile(sb):
        print("❌ 登录界面没有生成 cf-turnstile-response")
        sb.save_screenshot("login_turnstile_fail.png")
        return False

    token = read_turnstile_token(sb)
    if len(token) <= 100:
        print("❌ 提交前令牌已失效或被清空")
        sb.save_screenshot("login_turnstile_fail.png")
        return False

    print(f"🖱️ 提交登录表单（令牌长度 {len(token)}）...")
    sb.click("#submit")

    print("⏳ 等待登录跳转...")
    for _ in range(15):
        time.sleep(1)
        cur_url = sb.get_current_url().split("?")[0].lower()
        page_title = sb.get_title() or ""
        if (
            cur_url.startswith(f"{BASE_URL}/dashboard")
            or "dashboard" in page_title.lower()
            or "控制面板" in page_title
        ):
            print(f"✅ 登录成功！(URL: {sb.get_current_url()}, Title: {page_title})")
            return True

    print(f"❌ 登录失败，页面未跳转到账户页。(URL: {sb.get_current_url()}, Title: {sb.get_title() or ''})")
    sb.save_screenshot("login_failed.png")
    return False


def _read_alert(sb):
    """读取页面第一个 Bootstrap alert 的文本，找不到返回空串"""
    try:
        el = sb.find_element("div.alert", timeout=4)
        return (el.text or "").strip()
    except Exception:
        return ""


def _goto_server_detail(sb) -> bool:
    """在 Dashboard 首页查找并点击 See 进入服务器详情页"""
    print("\n🖥️  正在进入服务器续期页...")
    time.sleep(5)

    # 检查页面顶部是否已有"还无法续期"全局提示
    alert_text = _read_alert(sb)
    if alert_text and "can't renew" in alert_text.lower():
        print(f"ℹ️  页面顶部提示: {alert_text}")
        send_tg_message("ℹ️", "⚠️ 未到续期时间", alert_text)
        return False

    # 多种选择器尝试查找 See 链接
    selectors = [
        'a[href*="/servers/edit?id="]',
        'td a[href*="/servers/edit"]',
        'table a[href*="/servers/edit"]',
        'table td a',
    ]

    see_link = None
    for sel in selectors:
        try:
            see_link = sb.find_element(sel, timeout=8)
            print(f"✅ 通过选择器找到链接: {sel}")
            break
        except Exception:
            continue

    # 选择器全部失败，尝试通过文本内容查找
    if see_link is None:
        print("⚠️ 选择器未命中，尝试文本匹配...")
        try:
            for a in sb.find_elements("a"):
                if (a.text or "").strip().lower() == "see":
                    see_link = a
                    print("✅ 通过文本 'See' 找到链接")
                    break
        except Exception:
            pass

    if see_link is None:
        # 打印调试信息帮助排查
        cur_url = sb.get_current_url()
        title = sb.get_title() or ""
        print(f"❌ 未找到 'See' 链接")
        print(f"当前 URL: {cur_url}")
        print(f"页面标题: {title}")
        try:
            links = sb.find_elements("a")
            print(f"     页面共 {len(links)} 个链接:")
            for a in links[:20]:
                href = a.get_attribute("href") or ""
                txt  = (a.text or "").strip()[:30]
                if href:
                    print(f"       - [{txt}] -> {href}")
        except Exception:
            pass
        sb.save_screenshot("servers_page_fail.png")
        return False

    print("🖱️  点击 'See' 进入服务器详情页...")
    see_link.click()
    time.sleep(5)
    print(f"📄 当前页面: {sb.get_current_url()}")
    return True


def _open_renew_modal(sb) -> bool:
    """滚动到 Renew 按钮并点击，打开模态框"""
    print("\n🔄 查找 Renew 按钮...")
    try:
        renew_btn = sb.find_element('button[data-bs-target="#renew-modal"]', timeout=10)
    except Exception:
        try:
            renew_btn = sb.find_element('button.btn.btn-outline-primary', timeout=5)
        except Exception:
            print("  ❌ 未找到 Renew 按钮")
            return False

    sb.execute_script("""
        (function(){
            var btn = document.querySelector('button[data-bs-target="#renew-modal"]')
                     || document.querySelector('button.btn.btn-outline-primary');
            if (btn) btn.scrollIntoView({behavior:'smooth',block:'center'});
        })()
    """)
    time.sleep(0.8)
    renew_btn.click()
    print("🖱️ 已点击 Renew 按钮，等待确认框...")
    time.sleep(3)

    try:
        sb.find_element('div.modal.show', timeout=5)
        print("✅ Renew 模态框已弹出")
        return True
    except Exception:
        print("⚠️ 模态框未弹出")
        return False


# def _solve_altcha(sb) -> bool:
#     """处理 ALTCHA 人机验证"""
#     print("\n🔐 处理 ALTCHA 人机验证...")
#     time.sleep(2)
#
    # 先检查是否已自动通过
#     if sb.execute_script(_ALTCHA_SOLVED_JS):
#         print("✅ ALTCHA 已自动通过")
#         return True
#
    # 展开模态框内 iframe 并获取坐标
#     coords = None
#     try:
#         coords = sb.execute_script(_ALTCHA_EXPAND_JS)
#     except Exception:
#         pass
#
#     if coords:
#         print(f"  📍 找到模态框内 iframe 坐标: ({coords['cx']}, {coords['cy']})")
#
    # 最多尝试 3 轮
#     for attempt in range(3):
#         if sb.execute_script(_ALTCHA_SOLVED_JS):
#             print(f"✅ ALTCHA 验证通过（第 {attempt + 1} 轮）")
#             return True
#
        # 策略 1: xdotool 物理点击 iframe 坐标
#         if coords:
#             try:
#                 wi = sb.execute_script(_WININFO_JS)
#             except Exception:
#                 wi = {"sx": 0, "sy": 0, "oh": 800, "ih": 768}
#             bar = wi["oh"] - wi["ih"]
#             ax  = coords["cx"] + wi["sx"]
#             ay  = coords["cy"] + wi["sy"] + bar
#             print(f"🖱️  ALTCHA点击复选框  ({ax}, {ay})")
#             _xdotool_click(ax, ay)
#
        # 策略 2: SeleniumBase 原生点击模态框内 iframe 元素
#         try:
#             iframes = sb.find_elements('div.modal.show iframe')
#             for iframe in iframes:
#                 try:
#                     iframe.click()
#                     print("🖱️  SeleniumBase 点击模态框 iframe")
#                 except Exception:
#                     pass
#         except Exception:
#             pass
#
        # 策略 3: JS 遍历模态框内所有可点击元素
#         sb.execute_script("""
#             (function(){
#                 var modal = document.querySelector('div.modal.show');
#                 if (!modal) return;
#                 // 点击 iframe
#                 var iframes = modal.querySelectorAll('iframe');
#                 for (var i = 0; i < iframes.length; i++) {
#                     iframes[i].click();
#                     iframes[i].dispatchEvent(new MouseEvent('click', {bubbles:true}));
#                 }
#                 // 点击含 checkbox 的 label
#                 var labels = modal.querySelectorAll('label');
#                 for (var j = 0; j < labels.length; j++) {
#                     var txt = (labels[j].textContent || '').toLowerCase();
#                     if (txt.includes('robot') || txt.includes('captcha') || txt.includes('verify'))
#                         labels[j].click();
#                 }
#                 // 点击 checkbox
#                 var cbs = modal.querySelectorAll('input[type="checkbox"]');
#                 for (var k = 0; k < cbs.length; k++) {
#                     if (!cbs[k].disabled) {
#                         cbs[k].click();
#                         cbs[k].dispatchEvent(new MouseEvent('click', {bubbles:true}));
#                     }
#                 }
#             })()
#         """)
#
        # 等待验证结果
#         for _ in range(6):
#             time.sleep(1)
#             if sb.execute_script(_ALTCHA_SOLVED_JS):
#                 print(f"✅ ALTCHA 验证通过（第 {attempt + 1} 轮）")
#                 return True
#
#         print(f"  ⚠️ 第 {attempt + 1} 轮未通过，重试...")
        # 重新获取坐标（iframe 可能已重新渲染）
#         try:
#             new_coords = sb.execute_script(_ALTCHA_EXPAND_JS)
#             if new_coords:
#                 coords = new_coords
#         except Exception:
#             pass
#
#     print("  ❌ ALTCHA 3 轮均失败")
#     return False
#
#

def _submit_renew(sb):
    """点击模态框内的 Renew 提交按钮"""
    print("🖱️  点击模态框中的 Renew 按钮...")
    try:
        submit = sb.find_element('div.modal-footer button.btn.btn-primary', timeout=10)
        submit.click()
    except Exception:
        sb.execute_script("""
            (function(){
                var m = document.querySelector('button.btn.btn-primary');
                if (!m) return;
                var bs = m.querySelectorAll('button');
                for (var i = 0; i < bs.length; i++)
                    if (/renew/i.test(bs[i].textContent)) bs[i].click();
            })()
        """)
    time.sleep(8)


def _check_renew_result(sb):
    """读取页面 alert 提示，判断续期结果并推送 TG 通知"""
    print("\n📋 检查续期结果...")
    alert_text = _read_alert(sb)
    if not alert_text:
        time.sleep(3)
        alert_text = _read_alert(sb)

    if alert_text:
        print(f"📩 页面提示: {alert_text}")
        low = alert_text.lower()
        if "can't renew" in low or "unable" in low:
            send_tg_message("⏳", "未到续期时间", alert_text)
        elif any(kw in low for kw in ( "renewed", "success", "extended")):
            send_tg_message("✅", "续期成功", alert_text)
        else:
            send_tg_message("ℹ️", "续期操作已执行", alert_text)
    else:
        print("ℹ️ 未检测到明确的提示框，可能续期操作未生效")
        send_tg_message("ℹ️", "续期操作已执行", "未检测到明确提示")


def renew_server(sb):
    """登录成功后调用：自动进入详情页 -> Renew -> ALTCHA -> 提交"""
    print("\n" + "#" * 25)
    print("  开始自动续期流程")
    print("#" * 25)

    if not _goto_server_detail(sb):
        return

    if not _open_renew_modal(sb):
        return

    # altcha_ok = _solve_altcha(sb)
    # if not altcha_ok:
    #     print("⚠️ ALTCHA 验证未通过，仍尝试提交 Renew...")

    _submit_renew(sb)
    _check_renew_result(sb)


# ===== Cloudflare WARP 网络 =====

def _trace_exit():
    """读取当前进程出口。1.1.1.1/cdn-cgi/trace 会同时给出 IP 和是否经过 WARP。"""
    try:
        text = requests.get("https://1.1.1.1/cdn-cgi/trace", timeout=10).text
    except Exception as e:
        return {"error": str(e)}
    info = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            info[key] = value.strip()
    return info


def print_exit_ip(sb=None):
    """优先读取浏览器自己的出口，避免系统请求和 Chrome 看到的地址不同。"""
    if sb is not None:
        try:
            sb.open("https://1.1.1.1/cdn-cgi/trace")
            text = sb.get_text("body") or ""
            info = {}
            for line in text.splitlines():
                if "=" in line:
                    key, value = line.split("=", 1)
                    info[key.strip()] = value.strip()
            if info.get("ip"):
                print(
                    f"📍 浏览器出口 IP: {info['ip']}  "
                    f"warp={info.get('warp', '?')}  colo={info.get('colo', '?')}"
                )
                return info["ip"]
        except Exception:
            pass

    info = _trace_exit()
    if info.get("ip"):
        print(
            f"📍 系统出口 IP: {info['ip']}  "
            f"warp={info.get('warp', '?')}  colo={info.get('colo', '?')}"
        )
        return info["ip"]
    print(f"⚠️ 获取出口 IP 失败: {info.get('error', '未知')}")
    return ""


def _prefer_ipv4():
    """Turnstile 之前看到的是 WARP 的 IPv6。只在 Linux 且显式开启时临时关闭 IPv6。"""
    if os.environ.get("KATABUMP_IPV4_ONLY", "1") == "0":
        return False
    if os.name != "posix" or not shutil.which("sysctl"):
        print("ℹ️ 当前环境不能关闭 IPv6，浏览器可能仍走 WARP 的 IPv6")
        return False
    print("🌐 临时关闭 IPv6，让浏览器和 Turnstile 使用 WARP 的 IPv4...")
    ok = True
    for key in ("net.ipv6.conf.all.disable_ipv6=1", "net.ipv6.conf.default.disable_ipv6=1"):
        try:
            subprocess.run(["sudo", "sysctl", "-w", key], check=True, timeout=15)
        except Exception as e:
            ok = False
            print(f"⚠️ 关闭 IPv6 失败: {e}")
    return ok


def restart_warp():
    """重新注册 WARP，并确认 trace 里的 IP 确实变了。"""
    if not shutil.which("warp-cli"):
        print("⚠️ 未找到 warp-cli，跳过 WARP 重连")
        return False
    _prefer_ipv4()
    print("🔄 正在重启 WARP 以更换 IP...")
    old = _trace_exit()
    old_ip = old.get("ip", "未知")
    print(f"📍 当前 IP: {old_ip}  warp={old.get('warp', '?')}")

    try:
        subprocess.run(
            ["sudo", "warp-cli", "--accept-tos", "disconnect"],
            check=False, timeout=30,
        )
        time.sleep(3)
        try:
            subprocess.run(
                ["sudo", "warp-cli", "--accept-tos", "registration", "delete"],
                check=True, timeout=30,
            )
        except subprocess.CalledProcessError:
            print("⚠️ 删除 WARP 注册失败（可能未注册），继续...")
        subprocess.run(
            ["sudo", "warp-cli", "--accept-tos", "registration", "new"],
            check=True, timeout=30,
        )
        subprocess.run(
            ["sudo", "warp-cli", "--accept-tos", "mode", "warp"],
            check=False, timeout=30,
        )
        time.sleep(2)
        subprocess.run(
            ["sudo", "warp-cli", "--accept-tos", "connect"],
            check=True, timeout=30,
        )
        time.sleep(10)
        new = _trace_exit()
        new_ip = new.get("ip", "")
        print(f"✅ WARP 重连完成，新 IP: {new_ip or '未知'}  warp={new.get('warp', '?')}")
        if not new_ip or new_ip == old_ip:
            print("⚠️ trace 中的出口 IP 没有变化")
            return False
        if ":" in new_ip:
            print("⚠️ 新出口仍是 IPv6，Turnstile 可能继续拒绝发放令牌")
        return True
    except FileNotFoundError:
        print("⚠️ 未找到 warp-cli，跳过 WARP 重连")
        return False
    except Exception as e:
        print(f"❌ WARP 重连失败: {e}")
        return False


def run_browser_session():
    """启动浏览器。系统级 WARP 不需要再给浏览器加代理。"""
    sb_kwargs = {"uc": True, "headless": False}
    proxy = (os.environ.get("KATABUMP_PROXY") or "").strip()
    if proxy:
        sb_kwargs["proxy"] = proxy
        print(f"🌐 浏览器使用 KATABUMP_PROXY: {proxy}")
    else:
        print("🌐 浏览器跟随系统出口；WARP 处于 warp 模式时不要再设置代理")
    print("🚀 启动浏览器...")
    with SB(**sb_kwargs) as sb:
        print_exit_ip(sb)
        if login(sb):
            renew_server(sb)
            return True
        print("\n❌ 登录失败")
        return False


def main():
    if not EMAIL or not PASSWORD:
        print("❌ 缺少环境变量 KATABUMP_EMAIL 或 KATABUMP_PASSWORD")
        return

    print("#" * 25)
    print("   katabump 自动登录续期")
    print("#" * 25)
    print("🌐 使用 Cloudflare WARP；登录前必须等到 cf-turnstile-response 写入表单")
    if shutil.which("warp-cli"):
        _prefer_ipv4()

    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        print(f"\n🔁 第 {attempt}/{max_attempts} 次尝试")
        if attempt > 1:
            print("先更换 WARP IP 再重新登录...")
            if not restart_warp():
                print("⚠️ WARP 未能更换 IP，停止重试")
                break

        if run_browser_session():
            return

    print("\n❌ 多次尝试后仍登录失败，终止后续续期操作。")
    send_tg_message("❌", "登录失败", "未知")


if __name__ == "__main__":
    main()
