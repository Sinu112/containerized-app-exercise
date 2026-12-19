"""Flask application for capturing and viewing camera analyses."""

import os

from flask import Flask, jsonify, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from camera_web.routes import pages


def create_app(config=None, database=None):
    """Create an app; tests may inject an isolated database."""
    app = Flask(__name__)
    app.config.from_mapping(
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
        MONGO_URI=os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
        MONGO_DB=os.getenv("MONGO_DB", "reportlens"),
    )
    app.config.update(config or {})
    if database is None:
        mongo = MongoClient(
            app.config["MONGO_URI"], serverSelectionTimeoutMS=3000, tz_aware=True
        )
        app.extensions["mongo_client"] = mongo
        database = mongo[app.config["MONGO_DB"]]
    app.extensions["database"] = database
    app.register_blueprint(pages)

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error=error.description), error.code
        return error

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        return jsonify(error="Upload must be smaller than 5 MB."), 413

    @app.errorhandler(PyMongoError)
    def unavailable(error):
        app.logger.error("Database unavailable: %s", error)
        return jsonify(error="Database unavailable. Please try again shortly."), 503

    return app
