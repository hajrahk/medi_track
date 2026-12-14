"""MediTrack application entry point."""
from flask import Flask, render_template, session

from config import Config
from routes import (
    auth_routes,
    dashboard_routes,
    expiry_routes,
    image_routes,
    inventory_routes,
    medicine_routes,
    recall_routes,
    report_routes,
    user_routes,
)
from services.auth_service import csrf_token, verify_csrf


def create_app():
    Config.validate()
    app = Flask(__name__)
    app.config.from_object(Config)

    app.before_request(verify_csrf)
    app.jinja_env.globals["csrf_token"] = csrf_token

    app.register_blueprint(auth_routes.bp)
    app.register_blueprint(dashboard_routes.bp)
    app.register_blueprint(image_routes.bp)
    app.register_blueprint(medicine_routes.bp)
    app.register_blueprint(inventory_routes.bp)
    app.register_blueprint(expiry_routes.bp)
    app.register_blueprint(recall_routes.bp)
    app.register_blueprint(report_routes.bp)
    app.register_blueprint(user_routes.bp)

    @app.context_processor
    def inject_user():
        return {"current_role": session.get("role"), "current_name": session.get("full_name")}

    @app.errorhandler(403)
    def forbidden(_e):
        return render_template("error.html", code=403, message="You do not have permission to view this page."), 403

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(413)
    def too_large(_e):
        return render_template("error.html", code=413, message="Uploaded file is too large."), 413

    @app.errorhandler(400)
    def bad_request(e):
        return render_template("error.html", code=400, message=getattr(e, "description", "Bad request")), 400

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=Config.DEBUG)
