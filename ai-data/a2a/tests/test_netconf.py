"""C8: 사내망 설정(프록시·사내 CA·주소)이 환경변수로만 정해진다."""

import ssl
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cellsure_ax import netconf


class NetconfTest(unittest.TestCase):

    def test_사내_CA가_없으면_기본_인증서를_쓴다(self):
        self.assertIsNone(netconf.ca_bundle({}))
        self.assertEqual(netconf.httpx_kwargs({}), {})
        self.assertEqual(netconf.openai_kwargs({}), {})

    def test_CA_번들_경로는_AX_CA_BUNDLE이_SSL_CERT_FILE보다_먼저다(self):
        env = {"SSL_CERT_FILE": "/b", "AX_CA_BUNDLE": "/a"}
        self.assertEqual(netconf.ca_bundle(env), "/a")
        self.assertEqual(netconf.ca_bundle({"SSL_CERT_FILE": "/b"}), "/b")

    def test_없는_CA_파일이면_시작을_거부한다(self):
        with self.assertRaises(SystemExit) as e:
            netconf.ssl_context({"AX_CA_BUNDLE": "/nope/ca.pem"})
        self.assertIn("/nope/ca.pem", str(e.exception))

    def test_CA_번들이_있으면_그_컨텍스트로_httpx와_openai_클라이언트를_만든다(self):
        with tempfile.TemporaryDirectory() as tmp:
            pem = Path(tmp) / "ca.pem"
            pem.write_text(self._self_signed())
            env = {"AX_CA_BUNDLE": str(pem)}
            self.assertIsInstance(netconf.httpx_kwargs(env)["verify"], ssl.SSLContext)
            self.assertIn("http_client", netconf.openai_kwargs(env))

    def test_프록시_설정은_표준_환경변수에서_읽고_NO_PROXY를_존중한다(self):
        env = {"HTTPS_PROXY": "http://proxy.corp:3128", "NO_PROXY": "127.0.0.1,localhost"}
        self.assertEqual(netconf.proxy_for("https://api.openai.com/v1", env), "http://proxy.corp:3128")
        self.assertIsNone(netconf.proxy_for("http://127.0.0.1:8780/v1", env))
        self.assertIsNone(netconf.proxy_for("https://api.openai.com/v1", {}))

    def test_Graph_주소는_환경변수로_바꾼다(self):
        env = {"AX_GRAPH_URL": "https://graph.corp/v1.0/", "AX_GRAPH_LOGIN_URL": "https://login.corp"}
        self.assertEqual(netconf.graph_urls(env), ("https://graph.corp/v1.0", "https://login.corp"))
        self.assertEqual(netconf.graph_urls({}), ("https://graph.microsoft.com/v1.0", "https://login.microsoftonline.com"))

    def test_urllib_핸들러는_프록시와_CA를_함께_넣는다(self):
        handlers = netconf.url_handlers({"HTTPS_PROXY": "http://p:1"})
        names = {type(h).__name__ for h in handlers}
        self.assertEqual(names, {"ProxyHandler", "HTTPSHandler"})

    @staticmethod
    def _self_signed():
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
        import datetime
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test-ca")])
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(1).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=1))
                .sign(key, hashes.SHA256()))
        return cert.public_bytes(serialization.Encoding.PEM).decode()


if __name__ == "__main__":
    unittest.main()
