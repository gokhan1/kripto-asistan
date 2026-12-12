from fastapi import FastAPI

app = FastAPI(
    title="Kripto Asistanı API",
    version="0.1.0",
    description=(
        "Türkçe kripto piyasa analiz ürünü için başlangıç API'si. "
        "Bu sürüm canlı emir yürütmez; çalışma modu paper olarak sabittir."
    ),
)


@app.get("/health", tags=["sistem"])
def health() -> dict[str, str | bool]:
    """Servis sağlık kontrolü; exchange secret veya piyasa verisi kullanmaz."""
    return {
        "status": "ok",
        "trading_mode": "paper",
        "live_trading_available": False,
    }
