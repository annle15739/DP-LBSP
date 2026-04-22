"""
Flask 应用启动入口
"""

from dotenv import load_dotenv

load_dotenv()

from app import createApp

app = createApp()

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=True,
    )
