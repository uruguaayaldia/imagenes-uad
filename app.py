from flask import Flask, render_template, request, redirect, url_for, flash, session, g
from flask_sqlalchemy import SQLAlchemy
from flask_mail import Mail, Message
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadTimeSignature
from config import Config
import os
from functools import wraps
from geopy.geocoders import Nominatim

app = Flask(__name__)
app.config.from_object(Config)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(os.path.abspath(os.path.dirname(__file__)), 'site.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
mail = Mail(app)
s = URLSafeTimedSerializer(app.config['SECRET_KEY'])

# Database Models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    is_admin = db.Column(db.Boolean, nullable=False, default=False)
    businesses = db.relationship('Business', backref='owner', lazy=True)

class Business(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20))
    address = db.Column(db.String(200))
    website = db.Column(db.String(100))
    opening_days = db.Column(db.String(100))
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

@app.route('/')
def index():
    return render_template('index.html')

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not g.user or not g.user.is_admin:
            flash('Debes ser administrador para ver esta página.', 'danger')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        user = User.query.filter_by(email=email).first()
        if not user:
            # Make the first user an admin
            is_admin = not bool(User.query.first())
            user = User(email=email, is_admin=is_admin)
            db.session.add(user)
            db.session.commit()

        token = s.dumps(email, salt='email-confirm-salt')
        msg = Message('Tu enlace de inicio de sesión', sender=app.config['MAIL_DEFAULT_SENDER'], recipients=[email])
        link = url_for('login_with_token', token=token, _external=True)
        msg.body = f'Hola! Para iniciar sesión, haz clic en el siguiente enlace: {link}'
        try:
            mail.send(msg)
            flash('Te hemos enviado un enlace para iniciar sesión a tu correo electrónico.', 'info')
        except Exception as e:
            app.logger.error(f"Error al enviar correo: {e}")
            flash('No se pudo enviar el correo de inicio de sesión. Por favor, inténtalo de nuevo más tarde o contacta al administrador.', 'danger')

        return redirect(url_for('login'))

    return render_template('login.html')

@app.route('/login/<token>')
def login_with_token(token):
    try:
        email = s.loads(token, salt='email-confirm-salt', max_age=3600) # 1 hour expiry
        user = User.query.filter_by(email=email).first_or_404()
        session['user_id'] = user.id
        flash('Has iniciado sesión correctamente!', 'success')
        return redirect(url_for('index'))
    except (SignatureExpired, BadTimeSignature):
        flash('El enlace de inicio de sesión es inválido o ha expirado.', 'danger')
        return redirect(url_for('login'))

@app.before_request
def before_request():
    g.user = None
    if 'user_id' in session:
        g.user = User.query.get(session['user_id'])

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if g.user is None:
            flash('Debes iniciar sesión para ver esta página.', 'danger')
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html', user=g.user)

@app.route('/add_business', methods=['GET', 'POST'])
@login_required
def add_business():
    if request.method == 'POST':
        name = request.form['name']
        phone = request.form['phone']
        address = request.form['address']
        website = request.form['website']
        opening_days = request.form['opening_days']

        geolocator = Nominatim(user_agent="guia_comercial")
        location = geolocator.geocode(address)

        latitude = location.latitude if location else None
        longitude = location.longitude if location else None

        new_business = Business(
            name=name, phone=phone, address=address, website=website,
            opening_days=opening_days, latitude=latitude, longitude=longitude,
            owner=g.user
        )
        db.session.add(new_business)
        db.session.commit()
        flash('¡Tu negocio ha sido añadido con éxito!', 'success')
        return redirect(url_for('dashboard'))
    return render_template('add_business.html')

@app.route('/edit_business/<int:business_id>', methods=['GET', 'POST'])
@login_required
def edit_business(business_id):
    business = Business.query.get_or_404(business_id)
    if business.owner != g.user:
        flash('No tienes permiso para editar este negocio.', 'danger')
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        business.name = request.form['name']
        business.phone = request.form['phone']
        business.address = request.form['address']
        business.website = request.form['website']
        business.opening_days = request.form['opening_days']

        geolocator = Nominatim(user_agent="guia_comercial")
        location = geolocator.geocode(business.address)
        business.latitude = location.latitude if location else None
        business.longitude = location.longitude if location else None

        db.session.commit()
        flash('¡Tu negocio ha sido actualizado con éxito!', 'success')
        return redirect(url_for('dashboard'))

    return render_template('edit_business.html', business=business)

@app.route('/delete_business/<int:business_id>', methods=['POST'])
@login_required
def delete_business(business_id):
    business = Business.query.get_or_404(business_id)
    if business.owner != g.user:
        flash('No tienes permiso para eliminar este negocio.', 'danger')
        return redirect(url_for('dashboard'))

    db.session.delete(business)
    db.session.commit()
    flash('¡Tu negocio ha sido eliminado con éxito!', 'success')
    return redirect(url_for('dashboard'))

@app.route('/businesses')
def businesses():
    all_businesses = Business.query.all()
    return render_template('businesses.html', businesses=all_businesses)

@app.route('/logout')
def logout():
    session.pop('user_id', None)
    g.user = None
    flash('Has cerrado la sesión.', 'info')
    return redirect(url_for('index'))

@app.route('/admin')
@admin_required
def admin_dashboard():
    users = User.query.all()
    businesses = Business.query.all()
    return render_template('admin_dashboard.html', users=users, businesses=businesses)

@app.route('/admin/delete_user/<int:user_id>', methods=['POST'])
@admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.is_admin:
        flash('No se puede eliminar a un administrador.', 'danger')
        return redirect(url_for('admin_dashboard'))

    Business.query.filter_by(user_id=user.id).delete()
    db.session.delete(user)
    db.session.commit()
    flash(f'Usuario {user.email} eliminado con éxito.', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/delete_business/<int:business_id>', methods=['POST'])
@admin_required
def admin_delete_business(business_id):
    business = Business.query.get_or_404(business_id)
    db.session.delete(business)
    db.session.commit()
    flash(f'Negocio "{business.name}" eliminado con éxito.', 'success')
    return redirect(url_for('admin_dashboard'))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True, port=5001)