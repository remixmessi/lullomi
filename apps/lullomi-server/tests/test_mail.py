"""仅在回环地址接收合成账号邮件，校验真实 SMTP STARTTLS 对话。"""

import ipaddress
import ssl
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from socketserver import StreamRequestHandler, TCPServer
from threading import Thread

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.utils.timezone import now

from common.db import actor, change, one
from domains import models as m


def smtp_context(tmp_path, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now() - timedelta(minutes=1))
        .not_valid_after(now() + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False
        )
        .sign(key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    ca = tmp_path / "test.crt"
    ca.write_bytes(cert.public_bytes(pem))
    private = tmp_path / "test.key"
    private.write_bytes(
        key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    monkeypatch.setenv("SSL_CERT_FILE", str(ca))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(ca, private)
    return context


def test_local_smtp(author, tmp_path, monkeypatch, settings, django_capture_on_commit_callbacks):
    context = smtp_context(tmp_path, monkeypatch)
    delivered = []

    class Mailbox(StreamRequestHandler):
        timeout = 5

        def handle(self):
            self.wfile.write(b"220 localhost ready\r\n")
            assert self.rfile.readline().upper().startswith(b"EHLO ")
            self.wfile.write(b"250-localhost\r\n250 STARTTLS\r\n")
            assert self.rfile.readline().upper().startswith(b"STARTTLS")
            self.wfile.write(b"220 ready\r\n")
            with (
                context.wrap_socket(self.connection, server_side=True) as tls,
                tls.makefile("rb") as stream,
            ):
                for line in stream:
                    if line.upper().startswith(b"QUIT"):
                        tls.sendall(b"221 bye\r\n")
                        break
                    if line.upper().startswith(b"DATA"):
                        tls.sendall(b"354 continue\r\n")
                        data = []
                        for part in stream:
                            if part == b".\r\n":
                                break
                            data.append(part)
                        msg = BytesParser(policy=policy.default).parsebytes(b"".join(data))
                        delivered.append((str(msg["To"]), msg.get_content().strip()))
                    tls.sendall(b"250 OK\r\n")

    a = author
    with actor(a.id):
        change(one(m.Account, id=a.id), is_staff=True)
    with TCPServer(("127.0.0.1", 0), Mailbox) as server:
        settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
        settings.EMAIL_HOST, settings.EMAIL_PORT = server.server_address
        settings.DEFAULT_FROM_EMAIL = "sender@example.invalid"
        settings.EMAIL_HOST_USER = settings.EMAIL_HOST_PASSWORD = ""
        runner = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        runner.start()
        try:
            a.call("PATCH", "/admin/policy", {"verify_email": True, "mail_reset": True})
            target = {"email": "sink@example.invalid"}
            with django_capture_on_commit_callbacks(execute=True):
                a.call(
                    "POST",
                    "/auth/register",
                    target | {"username": "mailcheck", "password": "synthetic-123"},
                    201,
                )
            assert len(delivered) == 1 and delivered[0][0] == target["email"]
            verify = target | {"purpose": "verify_email"}
            reset_request = target | {"purpose": "reset_password"}
            with django_capture_on_commit_callbacks(execute=True):
                assert a.call("POST", "/auth/recovery", reset_request) == {"ok": True}
                assert a.call(
                    "POST", "/auth/recovery", verify | {"email": "absent@example.invalid"}
                ) == {"ok": True}
            assert len(delivered) == 1
            with django_capture_on_commit_callbacks(execute=True):
                a.call("POST", "/auth/recovery", verify)
            assert len(delivered) == 2
            a.call("POST", "/auth/verify", {"token": delivered[0][1]}, 422)
            a.call("POST", "/auth/verify", {"token": delivered[1][1]})
            with django_capture_on_commit_callbacks(execute=True):
                a.call("POST", "/auth/recovery", verify)
            assert len(delivered) == 2
            with django_capture_on_commit_callbacks(execute=True):
                a.call("POST", "/auth/recovery", target)
            assert len(delivered) == 3 and delivered[2][0] == target["email"]
            with django_capture_on_commit_callbacks(execute=True):
                a.call("POST", "/auth/recovery", reset_request)
            assert len(delivered) == 4
            reset = {"token": delivered[3][1], "password": "synthetic-456", "method": "email"}
            a.call("POST", "/auth/reset", reset | {"token": delivered[2][1]}, 422)
            a.call("POST", "/auth/reset", reset | {"method": "code", "username": "mailcheck"}, 422)
            a.call("POST", "/auth/reset", reset)
            a.call("POST", "/auth/reset", reset, 422)
        finally:
            server.shutdown()
            runner.join(timeout=5)
