# Python, Rust, C++ HTTP 부하 테스트

세 서버에서 `GET /json`을 호출하면 HTTP 200과 19바이트 JSON `{"message":"hello"}`를 반환한다. Python은 CPython 3.13.7과 Uvicorn 0.38.0, uvloop, httptools를 사용한다. Rust는 Axum 0.8.7과 Tokio 1.48.0을 단일 스레드 런타임으로 실행한다. C++는 µWebSockets 20.51.0과 µSockets의 Linux 이벤트 루프를 사용한다. 측정에는 Rust 1.91.1과 GCC 13.3.0을 사용했다.

## 실행

Linux x86-64에서 Python 3, uv, Rust 1.91.1 이상, C/C++ 컴파일러, make, Git, curl, taskset이 필요하다. 서버와 부하 생성기는 루프백 TCP 소켓을 사용할 수 있어야 한다.

```sh
make -j3 setup
python3 bench.py --output results/loopback.json
```

이 작업 환경에서는 Rust가 기본 `PATH` 밖에 설치되어 있어 빌드를 `PATH="$HOME/.rustup/toolchains/stable-x86_64-unknown-linux-gnu/bin:$PATH" make -j3 setup`으로 실행했다.

`--connections 1 32 128`, `--rates 5000 25000 75000`, `--seconds 4`, `--warmup 1`, `--rounds 3`이 기본값이다. 고정 요청률 테스트는 `--rate-connections 128`개의 연결을 사용한다. `--connections` 또는 `--rates`에 값을 주지 않으면 해당 유형의 시험을 건너뛴다.

## 측정 방식

- 서버마다 같은 CPU 코어 하나를 할당한다. oha 1.10.0은 별도 물리 코어에서 실행한다. HTTP/1.1 keep-alive를 사용하며, 매 실행 전에 동일한 본문과 연결 재사용을 확인한다.
- 동시 연결 수 시험에서는 각 연결이 응답을 받은 뒤 다음 요청을 보낸다. 고정 요청률 시험은 oha의 지연 보정을 사용해 요청이 생성기의 큐에 들어간 시점부터 응답 본문 수신까지 잰다.
- 처리량은 HTTP 200 응답 수를 oha가 기록한 실행 시간으로 나눈 값이다. HTTP 오류와 연결 오류를 따로 집계한다. 고정 요청률에 도달하지 못하면 완료 건수와 목표 건수의 차이도 함께 읽어야 한다. 종료 시점에 전송 대기 중인 요청은 오류 수에 들어가지 않는다.
- 테스트는 루프백에서 미리 준비된 JSON 바이트를 반환하는 비용을 측정한다. DB, JSON 직렬화, TLS, 외부 네트워크를 포함하는 서비스에는 별도 측정이 필요하다.

[측정 원본 및 요약](results/loopback.json)

## Rust와 C++ 계산 부하

`GET /mandelbrot/{tile}`은 요청마다 64×64 픽셀의 만델브로 타일을 렌더링한다. 좌표는 소수부 20비트의 고정소수점으로 표현하고 픽셀당 반복을 256회로 제한한다. 응답은 총 반복 횟수, 상한 전에 발산한 픽셀 수, 픽셀별 반복 횟수의 64비트 체크섬을 담은 JSON이다. 결과는 매번 다시 계산한다.

`--workload mandelbrot`는 Rust와 C++만 실행한다. 부하를 받는 타일은 기본값 1이며 `--tile`로 0부터 3까지 고를 수 있다. 측정 전 두 서버에서 네 타일의 응답 본문을 독립 Python 구현과 바이트 단위로 대조한다. 모두 동일한 keep-alive 연결을 사용한다.

```sh
make -j2 rust cpp
python3 bench.py --workload mandelbrot --connections 1 16 --rates 300 425 500 --seconds 4 --warmup 1 --rounds 4
```

위 명령은 최초 `make setup`을 통해 받은 oha를 사용한다. 두 서버를 같은 CPU에 한 번에 하나씩 실행하고, 반복마다 실행 순서를 바꾼다. 고정 요청률 시험은 연결 16개를 사용한다. 고정 요청률의 p99에는 부하 생성기 안에서 기다린 시간도 포함된다.

기록된 실행은 Intel Core i7-10700K의 WSL2 환경에서 타일 1을 사용했다. 이 타일의 요청 하나당 반복 횟수는 960,697회다.

[계산 부하 측정 원본 및 요약](results/mandelbrot.json)
