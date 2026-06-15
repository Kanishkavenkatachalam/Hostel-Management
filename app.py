from flask import Flask, render_template, request, redirect, session,flash
from functools import wraps
from db import get_db_connection

app = Flask(__name__)
app.secret_key = "hostel_secret_key"

# ---------------------------
# 🔐 ROLE DECORATOR
# ---------------------------
def role_required(*roles):
    def wrapper(func):
        @wraps(func)
        def decorated(*args, **kwargs):

            if 'role_id' not in session:
                return redirect('/login')

            # ✅ allows multiple roles
            if session['role_id'] not in roles:
                return "Access Denied"

            return func(*args, **kwargs)

        return decorated
    return wrapper


# ---------------------------
# 🏠 HOME
# ---------------------------
@app.route('/')
def home():
    return render_template('home.html')


# ---------------------------
# 🔐 LOGIN
# ---------------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':

        username = request.form['username']
        password = request.form['password']

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT * FROM users
            WHERE username=%s AND password=%s
        """, (username, password))

        user = cursor.fetchone()

        if user:
            session['user_id'] = user['user_id']
            session['role_id'] = user['role_id']

            if user['role_id'] == 1:
                return redirect('/admin')
            elif user['role_id'] == 2:
                return redirect('/warden')
            else:
                return redirect('/student')

        return "Invalid credentials"

    return render_template('login.html')


# ---------------------------
# 🆕 SIGNUP (AUTO ROOM ALLOCATION FIXED)
# ---------------------------
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':

        username = request.form['username']
        password = request.form['password']
        role_id = int(request.form['role_id'])

        conn = get_db_connection()
        cursor = conn.cursor()

        room_id = None

        # 👨‍🎓 ONLY STUDENTS GET ROOM
        if role_id == 3:

            capacity = request.form['capacity']

            # 🔥 FIXED QUERY (REAL AVAILABILITY)
            cursor.execute("""
                SELECT r.room_id
                FROM rooms r
                LEFT JOIN users u ON r.room_id = u.room_id
                WHERE r.capacity = %s
                GROUP BY r.room_id, r.capacity
                HAVING COUNT(u.user_id) < r.capacity
                LIMIT 1
            """, (capacity,))

            room = cursor.fetchone()

            # ❌ NO ROOM AVAILABLE
            if not room:
                flash("No available rooms for selected preference. Please contact admin.")
                return redirect('/signup')

            room_id = room[0]

        # ✅ INSERT USER
        cursor.execute("""
            INSERT INTO users (username, password, role_id, room_id)
            VALUES (%s, %s, %s, %s)
        """, (username, password, role_id, room_id))

        conn.commit()

        return redirect('/login')

    return render_template('signup.html')
# ---------------------------
# 👨‍💼 ADMIN DASHBOARD
# ---------------------------
@app.route('/admin')
@role_required(1)
def admin():

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Total students
    cursor.execute("SELECT COUNT(*) AS total FROM users WHERE role_id=3")
    total_students = cursor.fetchone()['total']

    # Total rooms
    cursor.execute("SELECT COUNT(*) AS total FROM rooms")
    total_rooms = cursor.fetchone()['total']

    # Available rooms (FIXED)
    cursor.execute("""
        SELECT COUNT(*) AS available
        FROM (
            SELECT r.room_id
            FROM rooms r
            LEFT JOIN users u ON r.room_id = u.room_id
            GROUP BY r.room_id, r.capacity
            HAVING COUNT(u.user_id) < r.capacity
        ) AS temp
    """)
    available_rooms = cursor.fetchone()['available']

    # Total complaints
    cursor.execute("SELECT COUNT(*) AS total FROM maintenance_requests")
    total_requests = cursor.fetchone()['total']

    # Pending complaints
    cursor.execute("""
        SELECT COUNT(*) AS pending 
        FROM maintenance_requests 
        WHERE status='pending'
    """)
    pending_requests = cursor.fetchone()['pending']

    return render_template(
        'admin.html',
        total_students=total_students,
        total_rooms=total_rooms,
        available_rooms=available_rooms,
        total_requests=total_requests,
        pending_requests=pending_requests
    )


@app.route('/warden')
@role_required(2)
def warden():
    return render_template('warden.html')


# ---------------------------
# 👨‍🎓 STUDENT DASHBOARD (FIXED)
# ---------------------------
@app.route('/student')
@role_required(3)
def student():

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT u.user_id, u.username, u.room_id, r.room_number
        FROM users u
        LEFT JOIN rooms r ON u.room_id = r.room_id
        WHERE u.user_id = %s
    """, (session['user_id'],))

    student = cursor.fetchone()

    return render_template('student.html', student=student)


# ---------------------------
# 🏠 ROOMS (ADMIN)
# ---------------------------
@app.route('/view_rooms')
@role_required(1)
def view_rooms():

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # FIXED OCCUPANCY (always correct)
    cursor.execute("""
        SELECT 
            r.room_id,
            r.room_number,
            r.capacity,
            COUNT(u.user_id) AS current_occupancy
        FROM rooms r
        LEFT JOIN users u ON r.room_id = u.room_id
        GROUP BY r.room_id
    """)

    rooms = cursor.fetchall()

    return render_template('view_rooms.html', rooms=rooms)


# ---------------------------
# 👥 ROOM MEMBERS
# ---------------------------
@app.route('/room_members/<int:room_id>')
@role_required(1)
def room_members(room_id):

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT user_id, username, role_id
        FROM users
        WHERE room_id=%s
    """, (room_id,))

    members = cursor.fetchall()

    return render_template('room_members.html', members=members, room_id=room_id)


# ---------------------------
# 🛠️ COMPLAINT SYSTEM (FIXED - NO FOREIGN KEY ISSUES)
# ---------------------------
@app.route('/add_request', methods=['GET', 'POST'])
@role_required(3)
def add_request():

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    user_id = session['user_id']

    # 🔥 Get room automatically from users table
    cursor.execute("""
        SELECT room_id 
        FROM users 
        WHERE user_id = %s
    """, (user_id,))

    user = cursor.fetchone()

    # ❌ If no room assigned
    if not user or user['room_id'] is None:
        return "No room assigned. Cannot submit complaint."

    room_id = user['room_id']

    # POST request → submit complaint
    if request.method == 'POST':

        description = request.form['description']

        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO maintenance_requests 
            (user_id, room_id, description, status)
            VALUES (%s, %s, %s, 'pending')
        """, (user_id, room_id, description))

        conn.commit()

        flash("Complaint submitted successfully")
        return redirect('/add_request')

    return render_template('add_request.html')

# ---------------------------
# 👨‍🎓 MY COMPLAINTS
# ---------------------------
@app.route('/my_requests')
@role_required(3)
def my_requests():

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT * FROM maintenance_requests
        WHERE user_id=%s
    """, (session['user_id'],))

    requests = cursor.fetchall()

    return render_template('my_requests.html', requests=requests)


# ---------------------------
# 🧑‍🔧 WARDEN VIEW ALL
# ---------------------------
# ---------------------------
# 🧑‍🔧 WARDEN VIEW ALL COMPLAINTS (ADMIN + WARDEN ONLY)
# ---------------------------
@app.route('/view_requests')
@role_required(1, 2)
def view_requests():

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT 
            m.request_id AS id,
            u.username AS student,
            r.room_number AS room,
            m.description,
            m.status
        FROM maintenance_requests m
        INNER JOIN users u ON m.user_id = u.user_id
        INNER JOIN rooms r ON m.room_id = r.room_id
        ORDER BY m.request_id DESC
    """)

    requests = cursor.fetchall()

    return render_template('view_requests.html', requests=requests)


# ---------------------------
# 🧑‍🔧 RESOLVE COMPLAINT (ONLY WARDEN)
# ---------------------------
@app.route('/update_request/<int:id>')
@role_required(2)   # ✅ ONLY WARDEN
def update_request(id):

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE maintenance_requests
        SET status='resolved'
        WHERE request_id=%s
    """, (id,))

    conn.commit()
    return redirect('/view_requests')

# ---------------------------
# 🚪 LOGOUT
# ---------------------------
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')
@app.route('/add_room', methods=['GET', 'POST'])
@role_required(1)
def add_room():

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        room_number = request.form['room_number']
        capacity = request.form['capacity']

        # 🔍 CHECK IF ROOM ALREADY EXISTS
        cursor.execute("""
            SELECT * FROM rooms WHERE room_number = %s
        """, (room_number,))

        existing_room = cursor.fetchone()

        if existing_room:
            flash("⚠️ Room already exists!")
            return redirect('/add_room')

        # ✅ INSERT NEW ROOM
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO rooms (room_number, capacity, current_occupancy)
            VALUES (%s, %s, 0)
        """, (room_number, capacity))

        conn.commit()
        flash("✅ Room added successfully!")

        return redirect('/view_rooms')

    return render_template('add_room.html')
@app.route('/add_student', methods=['GET', 'POST'])
@role_required(1)
def add_student():

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # 🔥 GET AVAILABLE ROOMS
    cursor.execute("""
    SELECT 
        room_id, 
        room_number,
        capacity,
        current_occupancy,
        (capacity - current_occupancy) AS seats_left
    FROM rooms
    WHERE current_occupancy < capacity
""")
    rooms = cursor.fetchall()

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        room_id = request.form['room_id']

        cursor = conn.cursor()

        # ✅ INSERT STUDENT
        cursor.execute("""
            INSERT INTO users (username, password, role_id, room_id)
            VALUES (%s, %s, 3, %s)
        """, (username, password, room_id))

        # ✅ UPDATE OCCUPANCY
        cursor.execute("""
            UPDATE rooms
            SET current_occupancy = current_occupancy + 1
            WHERE room_id = %s
        """, (room_id,))

        conn.commit()

        return redirect('/view_rooms')

    return render_template('add_student.html', rooms=rooms)

# ---------------------------
# 🚀 RUN APP
# ---------------------------
if __name__ == '__main__':
    app.run(debug=True)