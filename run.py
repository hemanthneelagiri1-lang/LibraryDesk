from app import create_app
from config import Config

app = create_app(Config)

if __name__ == "__main__":
    print("=" * 65)
    print(" LibraryDesk — Library Book Issue, Return & Fine Management System")
    print(f" Server running at: http://127.0.0.1:{Config.PORT}/")
    print("=" * 65)
    app.run(host="127.0.0.1", port=Config.PORT, debug=Config.DEBUG)
