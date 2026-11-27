from setuptools import setup, find_packages

setup(
    name="ai-content-crew",
    version="0.1.0",
    description="Multi-agent AI system for automated short-form video production",
    author="AI Content Crew",
    python_requires=">=3.11",
    packages=find_packages(),
    install_requires=[
        "ffmpeg-python>=0.2.0",
        "faster-whisper>=1.0.0",
        "fastapi>=0.104.0",
        "uvicorn[standard]>=0.24.0",
        "jinja2>=3.1.2",
        "python-multipart>=0.0.6",
        "ollama>=0.3.0",
        "google-api-python-client>=2.100.0",
        "google-auth-oauthlib>=1.1.0",
        "requests>=2.31.0",
        "edge-tts>=6.1.0",
        "aiosqlite>=0.19.0",
        "python-dotenv>=1.0.0",
        "pydantic>=2.5.0",
        "pydantic-settings>=2.1.0",
        "watchdog>=3.0.0",
        "Pillow>=10.0.0",
        "apscheduler>=3.10.0",
    ],
    entry_points={
        "console_scripts": [
            "crew-start=core.orchestrator:main",
            "crew-dashboard=dashboard.app:main",
        ],
    },
)
