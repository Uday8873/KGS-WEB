from flask import Flask, render_template, send_from_directory, redirect, url_for
import os
import requests
from flask import request, jsonify, make_response, redirect, url_for
import datetime
import hashlib
import json
import uuid
import secrets
from pathlib import Path
from urllib.parse import unquote, parse_qs
from html import unescape
from flask import request, jsonify, make_response, redirect, url_for, render_template
from supabase import create_client, Client
import datetime, secrets, uuid, os
from urllib.parse import parse_qs, unquote
from html import unescape

# Sunny Ji 😎 🌹

app = Flask(__name__,
    template_folder='src/templates',
    static_folder='src')
app.secret_key = os.environ.get('SECRET_KEY', 'your-default-secret-key')

# ---------------------------------------------
# YOUR SUPABASE DETAILS
# ---------------------------------------------
SUPABASE_URL = "https://pqeexvohvmmjmjpvqepw.supabase.co"
SUPABASE_SERVICE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InBxZWV4dm9odm1tam1qcHZxZXB3Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODMzODgwNTYsImV4cCI6MjA5ODk2NDA1Nn0.osAuU6PHifF5paIusBgiZN7gRTudrEykmDU_ESlpkfw"

supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

# ---------------------------------------------
# TELEGRAM CONFIGURATION - YAHAP TU APNI VALUES DAAL
# ---------------------------------------------
TELEGRAM_BOT_TOKEN = "8644120100:AAENFJ_by2Q7G-LeZfXNPNFPl0OiuJ_8NT8"  # @BotFather se lekar yahan daal
TELEGRAM_CHANNEL_ID = -1003926531327  # Tera channel ID yahan daal
TELEGRAM_CHANNEL_LINK = "https://t.me/+EWvy6b-rQUFkZTY1"  # Channel ka invite link

VERIFICATION_TIMEOUT_HOURS = 12

# ------------------------------
# Helper functions using Supabase
# ------------------------------

def get_or_create_user_id():
    user_id = request.cookies.get("user_id")
    if not user_id:
        user_id = str(uuid.uuid4())
    return user_id

def is_user_verified(user_id):
    data = supabase.table("users").select("*").eq("id", user_id).execute()
    if not data.data:
        return False

    last_time = data.data[0].get("last_verified")
    if not last_time:
        return False

    last_dt = datetime.datetime.fromisoformat(last_time).replace(tzinfo=None)
    diff_hours = (datetime.datetime.now() - last_dt).total_seconds() / 3600

    return diff_hours < VERIFICATION_TIMEOUT_HOURS

def generate_verify_token(user_id):
    token = secrets.token_urlsafe(32)

    # ensure user exists in users table
    supabase.table("users").upsert({
        "id": user_id,
        "last_verified": None
    }).execute()

    # now insert token
    supabase.table("tokens").insert({
        "token": token,
        "user_id": user_id,
        "created_at": datetime.datetime.now().isoformat(),
        "used": False
    }).execute()

    return token

def validate_token(token, user_id):
    info = supabase.table("tokens").select("*").eq("token", token).execute()
    if not info.data:
        return False

    data = info.data[0]
    if data["used"] or data["user_id"] != user_id:
        return False

    created = datetime.datetime.fromisoformat(data["created_at"]).replace(tzinfo=None)
    diff = (datetime.datetime.now() - created).total_seconds()

    return diff < 3600

def mark_token_used(token):
    supabase.table("tokens").update({"used": True}).eq("token", token).execute()

def mark_user_verified(user_id):
    supabase.table("users").upsert({
        "id": user_id,
        "last_verified": datetime.datetime.now().isoformat()
    }).execute()

# ------------------------------
# TELEGRAM VERIFICATION ROUTE - YEH NAYA HAI
# ------------------------------
@app.route('/telegram-verify', methods=['POST'])
def telegram_verify():
    user_id = get_or_create_user_id()
    data = request.get_json()
    input_value = data.get('username', '').strip()  # username ya chat ID dono aa sakte
    
    if not input_value:
        return jsonify({'success': False, 'error': 'Username or Chat ID required'}), 400
    
    # Clean - remove @ agar ho to
    clean_input = input_value.lstrip('@')
    
    try:
        # PEHLE CHECK: Agar numeric hai (chat ID) to direct check
        if clean_input.lstrip('-').isdigit():
            chat_id = int(clean_input)
            
            # Direct channel membership check
            check_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getChatMember"
            params = {
                'chat_id': TELEGRAM_CHANNEL_ID,
                'user_id': chat_id
            }
            
            resp = requests.get(check_url, params=params, timeout=10)
            data = resp.json()
            
            if data.get('ok'):
                status = data.get('result', {}).get('status')
                if status in ['member', 'administrator', 'creator']:
                    mark_user_verified(user_id)
                    return jsonify({'success': True}), 200
                else:
                    return jsonify({'success': False, 'error': 'You are not a member of the channel'}), 400
            else:
                # Agar error aaye to username se try karo
                pass  # Neeche username check pe jayega
        
        # DOSRA CHECK: Username se try karo (bot start hona chahiye)
        get_updates_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
        updates_resp = requests.get(get_updates_url, timeout=10)
        updates_data = updates_resp.json()
        
        user_id_found = None
        
        if updates_data.get('ok'):
            for update in updates_data.get('result', []):
                # Find user by username
                if 'message' in update:
                    from_user = update['message'].get('from', {})
                elif 'my_chat_member' in update:
                    from_user = update['my_chat_member'].get('from', {})
                else:
                    continue
                
                # Username match
                if from_user.get('username', '').lower() == clean_input.lower():
                    user_id_found = from_user.get('id')
                    break
                
                # First name/last name match bhi try kar sakte ho agar username nahi hai
                full_name = f"{from_user.get('first_name', '')} {from_user.get('last_name', '')}".strip().lower()
                if clean_input.lower() in full_name:
                    user_id_found = from_user.get('id')
                    break
        
        if user_id_found:
            # Channel membership check for this user
            check_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getChatMember"
            params = {
                'chat_id': TELEGRAM_CHANNEL_ID,
                'user_id': user_id_found
            }
            
            resp = requests.get(check_url, params=params, timeout=10)
            data = resp.json()
            
            if data.get('ok'):
                status = data.get('result', {}).get('status')
                if status in ['member', 'administrator', 'creator']:
                    mark_user_verified(user_id)
                    return jsonify({'success': True}), 200
        
        # AGAR KUCH NAHI MILA
        return jsonify({
            'success': False, 
            'error': 'Verification failed. Make sure:\n• You joined the channel\n• You entered correct Chat ID/Username\n• If using username, start the bot first: @YourBotUsername'
        }), 400
            
    except Exception as e:
        print(f"Telegram verification error: {str(e)}")
        return jsonify({'success': False, 'error': 'Verification failed. Please try again.'}), 500
            
            

# ------------------------------
# ROUTES
# ------------------------------

@app.route('/verify')
def verify_page():
    user_id = get_or_create_user_id()
    resp = make_response(render_template("home/verify.html"))
    resp.set_cookie('user_id', user_id, max_age=365*86400)
    return resp

@app.route('/how-to-verify')
def how_to_verify_page():
    user_id = get_or_create_user_id()
    resp = make_response(render_template('home/how-to-verify.html'))
    resp.set_cookie('user_id', user_id, max_age=365*24*3600)
    return resp

# OLD LINK GENERATOR - AB ISKI ZAROORAT NAHI, COMMENT KAR DIYA
"""
@app.route('/generate_link', methods=['POST'])
def generate_link():
    import requests

    user_id = request.cookies.get('user_id')
    if not user_id:
        return jsonify({'error': 'No user_id found'}), 400

    try:
        verify_token = generate_verify_token(user_id)
        domain = request.host_url.rstrip('/')
        callback_url = f"{domain}/verified?uid={user_id}&token={verify_token}"

        api_url = "https://arolinks.com/api"
        params = {
            "api": "58752716f61fd9cf2b4d870f6c4319375c6cb63c",
            "url": callback_url
        }

        response = requests.get(api_url, params=params)
        data = response.json()

        if data.get("status") != "success":
            return jsonify({"error": "Links API failed", "response": data}), 500

        short_url = data.get("shortenedUrl")

        return jsonify({
            'success': True,
            'short_url': short_url,
            'callback_url': callback_url
        }), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500
"""

@app.route('/verified')
def verified():
    # Raw incoming values
    uid = request.args.get("uid")
    token = request.args.get("token")

    # If messed / encoded incorrectly we try to repair:
    if not uid or not token:
        raw = request.query_string.decode("utf-8", errors="ignore")

        # HTML decode (handles &amp;, &amp;3B, etc)
        raw = unescape(raw)

        # Replace weird broken encodings (amp%3B, amp; etc)
        raw = raw.replace("amp%3B", "&").replace("amp;", "&").replace("amp", "&")

        # URL decode twice (fix %xx and double encoded token)
        raw = unquote(unquote(raw))

        # parse query string now
        parsed = parse_qs(raw)

        uid = uid or (parsed.get("uid") or [None])[0]
        token = token or (parsed.get("token") or [None])[0]

    if not uid or not token:
        return "Missing uid or token", 400

    # Validate the token normally
    if not validate_token(token, uid):
        return "Invalid or expired verification token", 400

    mark_token_used(token)
    mark_user_verified(uid)

    resp = make_response(redirect(url_for("home")))
    resp.set_cookie("user_id", uid, max_age=365*24*3600)
    return resp


@app.route('/status')
def status():
    user_id = get_or_create_user_id()

    # fetch user record from supabase
    info = supabase.table("users").select("*").eq("id", user_id).execute()

    resp = {
        "verified": False,
        "user_id": user_id,
        "hours_left": 0,
        "minutes_left": 0,
        "seconds_left": 0
    }

    if info.data:
        last_verified = info.data[0].get("last_verified")
        if last_verified:
            last_dt = datetime.datetime.fromisoformat(last_verified).replace(tzinfo=None)
            now = datetime.datetime.now()

            elapsed = (now - last_dt).total_seconds()
            timeout = VERIFICATION_TIMEOUT_HOURS * 3600
            remain = max(0, timeout - elapsed)

            if remain > 0:
                resp["verified"] = True
                resp["hours_left"] = remain // 3600
                resp["minutes_left"] = (remain % 3600) // 60
                resp["seconds_left"] = remain % 60

    final_resp = make_response(jsonify(resp))
    final_resp.set_cookie("user_id", user_id, max_age=365*24*3600)
    return final_resp

@app.before_request
def check_verification():
    protected_routes = ['/test-series', '/lesson']
    
    if any(request.path.startswith(route) for route in protected_routes):
        user_id = get_or_create_user_id()
        if not is_user_verified(user_id):
            resp = make_response(redirect(url_for('verify_page')))
            resp.set_cookie('user_id', user_id, max_age=365*24*3600)
            return resp
        

SECRET = "maatkarlala@4_Sunny"
API_BASE = "https://middle-api-2.vercel.app/"
@app.route('/home')
def home():
    return render_template('home/home.html')

@app.route('/')
def root_redirect():
    return redirect(url_for('home'))

@app.route('/css/<path:path>')
def serve_css(path):
    return send_from_directory('web-app/src/css', path)

@app.route('/js/<path:path>')
def serve_js(path):
    return send_from_directory('web-app/src/js', path)

@app.route('/batches')
def batches():
    return render_template('courses/batches.html')

@app.route('/batch/<int:batch_id>')
def batch_details(batch_id):
    return render_template('courses/batch_details.html', batch_id=batch_id)

@app.route('/<page>.html')
def render_page(page):
    return render_template(f'courses/{page}.html')

def get_time_code():
    now = datetime.datetime.utcnow()
    base = f"{now.year}{now.month:02d}{now.day:02d}{now.hour:02d}{SECRET}"
    return hashlib.sha256(base.encode()).hexdigest()[:8]

@app.route('/api/today/<int:course_id>')
def today_classes(course_id):
    code = get_time_code()
    url = f"{API_BASE}/{course_id}/today"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/updates/<int:course_id>')
def course_updates(course_id):
    code = get_time_code()
    url = f"{API_BASE}/{course_id}/update"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/lesson/<int:lesson_id>')
def lesson_details(lesson_id):
    code = get_time_code()
    url = f"{API_BASE}/{lesson_id}/lesson"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/test-series/<int:page>')
def test_series_list(page):
    code = get_time_code()
    url = f"{API_BASE}/test-series/{page}"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/test_details/<int:test_id>')
def test_details(test_id):
    code = get_time_code()
    url = f"{API_BASE}/test_deatis/{test_id}"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/test_media/<int:test_id>')
def test_media(test_id):
    code = get_time_code()
    url = f"{API_BASE}/test_media/{test_id}"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/quiz/<int:quiz_id>')
def quiz_details(quiz_id):
    code = get_time_code()
    url = f"{API_BASE}/quiz/{quiz_id}"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/course')
def redirect_course():
    whatsapp_link = "https://t.me/upscclasses24"
    return render_template('courses/whatsapp_update.html', whatsapp_link=whatsapp_link)

@app.route('/api/classroom/<int:course_id>')
def classroom_api(course_id):
    code = get_time_code()
    url = f"{API_BASE}/{course_id}/classroom"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/timetable/<int:course_id>')
def timetable_api(course_id):
    code = get_time_code()
    url = f"{API_BASE}/{course_id}/timetable"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/test-series')
def test_series_dashboard():
    page = int(request.args.get('page', 1))
    code = get_time_code()
    url = f"{API_BASE}/test-series/{page}"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        data = resp.json()
        tests = data.get('results', []) or data.get('tests', []) or data.get('data', []) or []
        total = data.get('total', len(tests))
        current_page = page
        per_page = data.get('per_page', 20)
        total_pages = max(1, (total + per_page - 1) // per_page)
    except Exception as e:
        return f"Failed to fetch test series!<br>Error: {e}", 500

    return render_template(
        'test_series/dashboard.html',
        tests=tests,
        total=total,
        current_page=current_page,
        total_pages=total_pages,
        test_series_dashboard_url=url_for('test_series_dashboard')
    )

@app.route('/test-series/<int:test_id>')
def test_series_details(test_id):
    code = get_time_code()
    test_url = f"{API_BASE}/test_deatis/{test_id}"
    media_url = f"{API_BASE}/test_media/{test_id}"
    try:
        test_resp = requests.get(test_url, headers={"X-TIME-CODE": code})
        test_data = test_resp.json() if test_resp.status_code == 200 else {}
        media_resp = requests.get(media_url, headers={"X-TIME-CODE": code})
        media_data = media_resp.json() if media_resp.status_code == 200 else {}
        overview = test_data.get('details', {}).get('overview', '')
        schedule_pdfs = test_data.get('details', {}).get('pdfs', [])
        solution_pdfs = media_data.get('pdf', [])
        videos = media_data.get('video', [])
        quizzes = test_data.get('quizzes', [])
    except Exception as e:
        return f"Failed to fetch test details!<br>Error: {e}", 500

    return render_template(
        'test_series/test_details.html',
        test=test_data,
        overview=overview,
        schedule_pdfs=schedule_pdfs,
        solution_pdfs=solution_pdfs,
        quizzes=quizzes,
        videos=videos,
        test_id=test_id
    )

@app.route('/api/video/<int:video_id>')
def video_details(video_id):
    code = get_time_code()
    url = f"{API_BASE}/Sunny_Ji/{video_id}"
    try:
        resp = requests.get(url, headers={"X-TIME-CODE": code})
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/view-pdf')
def view_pdf():
    pdf_url = request.args.get('url')
    pdf_title = request.args.get('title', 'PDF Viewer')
    pdf_name = request.args.get('name', '')
    if not pdf_name.endswith('.pdf'):
        pdf_name = f"{pdf_name}.pdf" if pdf_name else 'document.pdf'

    if not pdf_url:
        return "PDF URL is required", 400

    return render_template('courses/pdf_viewer.html',
                         pdf_url=pdf_url,
                         pdf_title=pdf_title,
                         pdf_name=pdf_name)

@app.errorhandler(404)
def page_not_found(e):
    return '<h2>404 - Page Not Found</h2><p>The page you are looking for does not exist. Please check the URL or go back to <a href="/home">Home</a>.</p>', 404

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
