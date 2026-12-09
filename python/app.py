BODY = b'{"message":"hello"}'


async def app(scope, receive, send):
    if scope["path"] != "/json":
        status, headers, body = 404, [], b""
    elif scope["method"] != "GET":
        status, headers, body = 405, [(b"allow", b"GET")], b""
    else:
        status, headers, body = 200, [(b"content-type", b"application/json")], BODY

    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [*headers, (b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})
