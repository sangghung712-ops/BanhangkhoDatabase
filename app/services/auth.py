import os
import hashlib
import hmac
from functools import wraps

from dotenv import load_dotenv
from flask import session, redirect, url_for, abort, request

from app.db import get_connection

import mysql.connector
from app.models import Customer
load_dotenv(override=True)


def la_admin(username: str, mat_khau: str) -> bool:
    admin_username = os.getenv("admin_username")
    admin_salt = os.getenv("admin_salt")
    admin_hash = os.getenv("admin_hash")
    if not (admin_username and admin_salt and admin_hash):
        return False                      # thiếu cấu hình .env thì không cho vào
    if username != admin_username:
        return False

    salt = bytes.fromhex(admin_salt)
    hash_nhap = hashlib.pbkdf2_hmac("sha256", mat_khau.encode(), salt, 200_000)
    hash_goc = bytes.fromhex(admin_hash)
    return hmac.compare_digest(hash_nhap, hash_goc)


def kiem_tra_user_trong_db(username: str, mat_khau: str):
    conn = get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT user_id, user_name, user_role FROM users "
            "WHERE user_name = %s AND user_password = %s",
            (username, mat_khau),
        )
        row = cur.fetchone()
    finally:
        conn.close()

    if row and row["user_role"] == "Customer":
        return {"user_id": row["user_id"], "username": row["user_name"], "role": "Customer"}
    return None


def dang_nhap(username: str, mat_khau: str):
    """Đúng: trả về dict {user_id, username, role}. Sai: trả về None."""
    if la_admin(username, mat_khau):
        return {"user_id": None, "username": username, "role": "Admin"}
    return kiem_tra_user_trong_db(username, mat_khau)

def khu_vuc_hien_tai():
    """URL bắt đầu bằng /admin thì dùng ngăn admin, còn lại dùng ngăn khách."""
    return "admin" if request.path.startswith("/admin") else "customer"


def luu_phien(nguoi_dung: dict):
    """Gọi sau khi dang_nhap() thành công. Admin và khách ghi vào hai ngăn riêng."""
    khu = "admin" if nguoi_dung["role"] == "Admin" else "customer"
    session[khu] = nguoi_dung
    return khu


def nguoi_dung_hien_tai():
    """Trả về dict {user_id, username, role} của khu vực hiện tại, hoặc None."""
    return session.get(khu_vuc_hien_tai())


def xoa_phien(khu=None):
    """Chỉ đăng xuất một ngăn, ngăn còn lại vẫn giữ nguyên."""
    session.pop(khu or khu_vuc_hien_tai(), None)

def yeu_cau_vai_tro(role: str):
    """Decorator: chưa đăng nhập thì về /login, sai quyền thì báo 403."""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            u = nguoi_dung_hien_tai()
            if u is None:
                return redirect(url_for("auth.login"))
            if u["role"] != role:
                abort(403)
            return f(*args, **kwargs)
        return wrapper
    return decorator
def dang_ky(username, mat_khau, ten, email, sdt, dia_chi):
    """Trả về None nếu thành công, hoặc chuỗi báo lỗi."""
    # Tên đăng nhập của admin nằm trong .env, không cho khách đăng ký trùng
    if username == os.getenv("admin_username"):
        return "Tên đăng nhập đã được sử dụng"

    try:
        Customer(user_id=0, name=ten, email=email, phone=sdt).validate()
    except ValueError as e:
        return str(e)

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.callproc("dang_ky_khach_hang",
                     [username, mat_khau, ten, email, sdt, dia_chi or None])
        conn.commit()
        return None
    except mysql.connector.Error as e:
        if e.errno == 1062:
            return "Tên đăng nhập, email hoặc số điện thoại đã được sử dụng"
        return e.msg
    finally:
        cur.close()
        conn.close()