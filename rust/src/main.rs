use axum::{
    Router,
    extract::Path,
    http::{StatusCode, header},
    response::IntoResponse,
    routing::get,
};
use std::{error::Error, net::Ipv4Addr};
use tokio::net::TcpListener;

async fn json() -> ([(header::HeaderName, &'static str); 1], &'static str) {
    (
        [(header::CONTENT_TYPE, "application/json")],
        r#"{"message":"hello"}"#,
    )
}

async fn mandelbrot(Path(tile): Path<String>) -> Result<impl IntoResponse, StatusCode> {
    let tile = match tile.as_str() {
        "0" => 0,
        "1" => 1,
        "2" => 2,
        "3" => 3,
        _ => return Err(StatusCode::BAD_REQUEST),
    };
    Ok((
        [(header::CONTENT_TYPE, "application/json")],
        render_tile(tile),
    ))
}

fn render_tile(tile: i64) -> String {
    const SCALE: i64 = 1 << 20;
    const LIMIT: u32 = 256;

    let mut total = 0;
    let mut escaped = 0;
    let mut checksum = 14_695_981_039_346_656_037_u64;

    for row in 0..64 {
        let cy = SCALE * 9 / 100 + row * 512;
        for column in 0..64 {
            let cx = -SCALE * 83 / 100 + tile * 32_768 + column * 512;
            let (mut x, mut y) = (0, 0);
            let mut count = 0;
            while count < LIMIT {
                let xx = x * x;
                let yy = y * y;
                if xx + yy > 4 * SCALE * SCALE {
                    break;
                }
                y = 2 * x * y / SCALE + cy;
                x = (xx - yy) / SCALE + cx;
                count += 1;
            }
            total += count;
            escaped += u32::from(count < LIMIT);
            checksum = (checksum ^ u64::from(count)).wrapping_mul(1_099_511_628_211);
        }
    }
    format!(r#"{{"iterations":{total},"escaped":{escaped},"checksum":"{checksum}"}}"#)
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), Box<dyn Error>> {
    let port: u16 = std::env::args().nth(1).ok_or("expected a port")?.parse()?;
    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, port)).await?;
    let app = Router::new()
        .route("/json", get(json))
        .route("/mandelbrot/{tile}", get(mandelbrot));
    axum::serve(listener, app).await?;
    Ok(())
}
