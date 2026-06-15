import mysql.connector

def get_db_connection():
    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        password="udumalpet",   # use YOUR password
        database="hostel_db"
    )
    return conn