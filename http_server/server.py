import asyncio
import os
import argparse
import logging
from datetime import datetime
from urllib.parse import unquote
MIME_TYPES = {
    '.html': 'text/html',
    '.css':  'text/css',
    '.js':   'application/javascript',
    '.jpg':  'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png':  'image/png',
    '.gif':  'image/gif',
    '.swf':  'application/x-shockwave-flash',
}

SERVER_NAME = "OTUS_HW"

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

def http_date():
    return datetime.utcnow().strftime('%a, %d %b %Y %H:%M:%S GMT')

def get_mime_type(path):
    ext = os.path.splitext(path)[1].lower()
    return MIME_TYPES.get(ext, 'application/octet-stream')

def prepare_path(path):
    decoded_path = unquote(path)
    clean_path = os.path.normpath(decoded_path).lstrip("/")
    return clean_path

class HTTPServer:
    def __init__(self, host, port, document_root):
        self.host = host
        self.port = port
        self.document_root = document_root

    async def handle_client(self, reader, writer):
        peername = writer.get_extra_info("peername")
        try:
            data = await reader.readuntil(b'\r\n\r\n')
            lines = data.decode(errors='ignore').splitlines()
            if not lines:
                writer.close()
                return

            request_line = lines[0]
            method, full_path, *_ = request_line.split()
            path, _, query_string = full_path.partition('?')

            logger.info("%s:%s → %s %s?%s", peername[0], peername[1], method, path, query_string)

            if method not in ("GET", "HEAD"):
                logger.info("→ 405 Method Not Allowed")
                await self.send_response(writer, 405, "Method Not Allowed")
                return

            rel_path = prepare_path(path)
            abs_path = os.path.join(self.document_root, rel_path)


            # if os.path.isdir(abs_path):
            #     abs_path = os.path.join(abs_path, "index.html")
            if path.endswith("/"):
                # Проверим: не указывает ли путь на файл (например, /file.html/)
                path_without_slash = path.rstrip("/")
                rel_path_without_slash = prepare_path(path_without_slash)
                abs_path_without_slash = os.path.join(self.document_root, rel_path_without_slash)

                if os.path.isfile(abs_path_without_slash):
                    logger.info("→ 404 Not Found: path points to file with trailing slash")
                    await self.send_response(writer, 404, "Not Found")
                    return

                # иначе добавляем index.html
                abs_path = os.path.join(abs_path, "index.html")

            if not abs_path.startswith(os.path.abspath(self.document_root)):
                logger.warning("→ 403 Forbidden (outside DOCUMENT_ROOT)")
                await self.send_response(writer, 403, "Forbidden")
                return

            if not os.path.exists(abs_path):
                logger.warning("→ 404 Not Found: %s", abs_path)
                await self.send_response(writer, 404, "Not Found")
                return

            if not os.access(abs_path, os.R_OK):
                logger.warning("→ 403 Forbidden: %s", abs_path)
                await self.send_response(writer, 403, "Forbidden")
                return

            content_type = get_mime_type(abs_path)
            file_size = os.path.getsize(abs_path)

            headers = {
                "Date": http_date(),
                "Server": SERVER_NAME,
                "Content-Length": str(file_size),
                "Content-Type": content_type,
                "Connection": "close"
            }

            logger.info("→ 200 OK: %s (%d bytes)", abs_path, file_size)
            await self.send_response(writer, 200, "OK", headers, abs_path if method == "GET" else None)
        except asyncio.IncompleteReadError:
            logger.warning("%s:%s → Incomplete request", *peername)
        except Exception as e:
            logger.error("Exception while handling request: %s", e, exc_info=True)
        finally:
            writer.close()
            await writer.wait_closed()

    async def send_response(self, writer, status_code, reason, headers=None, file_path=None):
        response_line = f"HTTP/1.1 {status_code} {reason}\r\n"
        writer.write(response_line.encode())

        headers = headers or {}
        headers.setdefault("Date", http_date())
        headers.setdefault("Server", SERVER_NAME)
        headers.setdefault("Connection", "close")

        for k, v in headers.items():
            writer.write(f"{k}: {v}\r\n".encode())
        writer.write(b"\r\n")

        if file_path:
            with open(file_path, "rb") as f:
                while chunk := f.read(8192):
                    writer.write(chunk)

        await writer.drain()

    async def start(self):
        server = await asyncio.start_server(self.handle_client, self.host, self.port)
        logger.info("Serving on %s:%d, DOCUMENT_ROOT = %s", self.host, self.port, self.document_root)
        async with server:
            await server.serve_forever()

def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("-r", dest="document_root", default="../",required=False, help="Document root directory")
    parser.add_argument("-p", dest="port", type=int, default=80, help="Port")
    return parser.parse_args()

if __name__ == "__main__":
    args = parse_args()
    server = HTTPServer("0.0.0.0", args.port, os.path.abspath(args.document_root))
    try:
        asyncio.run(server.start())
    except KeyboardInterrupt:
        logger.info("Server stopped by user.")
