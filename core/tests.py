"""
core.tests - 核心功能测试
"""
import secrets
import socket
import string
import threading
from datetime import date
from unittest import mock

from django.test import Client, TestCase

from core.models import (
    Cluster,
    DailyInstanceStat,
    DBInstance,
    Department,
    InstanceCredential,
)
from core.tasks import collect_daily_instance_stats, generate_random_password
from core.utils.crypto import decrypt_password, encrypt_password


class CryptoTest(TestCase):
    def test_encrypt_decrypt_roundtrip(self):
        plain = "P@ssw0rd-测试123"
        encrypted = encrypt_password(plain)
        self.assertNotEqual(bytes(encrypted), plain.encode())
        self.assertEqual(decrypt_password(encrypted), plain)

    def test_encrypt_same_plaintext_differs(self):
        # Fernet 带时间戳+随机 IV，同样明文两次密文不同
        self.assertNotEqual(encrypt_password("abc"), encrypt_password("abc"))


class PasswordGeneratorTest(TestCase):
    def test_random_password_meets_policy(self):
        pw = generate_random_password()
        self.assertEqual(len(pw), 20)
        self.assertTrue(any(c in string.ascii_lowercase for c in pw))
        self.assertTrue(any(c in string.ascii_uppercase for c in pw))
        self.assertTrue(any(c in string.digits for c in pw))
        self.assertTrue(any(c in "!@#$%^&*-_=+" for c in pw))

    def test_random_password_not_repeated(self):
        self.assertNotEqual(generate_random_password(), generate_random_password())


class TcpProbeTest(TestCase):
    def test_probe_open_port(self):
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        threading.Thread(target=server.accept, daemon=True).start()

        from core.services.probe import probe_tcp

        result = probe_tcp("127.0.0.1", port, timeout=2)
        self.assertTrue(result["reachable"])
        self.assertGreaterEqual(result["latency_ms"], 0)
        server.close()

    def test_probe_closed_port(self):
        from core.services.probe import probe_tcp

        # 挑一个大概率未监听的端口
        result = probe_tcp("127.0.0.1", 49999, timeout=1)
        self.assertFalse(result["reachable"])
        self.assertIn("error", result)


class ApiCrudTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.dep = Department.objects.create(name="交易平台部", code="trade")
        self.cluster = Cluster.objects.create(
            name="交易MySQL主库", env=Cluster.Env.PROD, department=self.dep
        )

    def test_department_crud(self):
        resp = self.client.post(
            "/api/departments/",
            data='{"name": "风控部", "code": "risk"}',
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        pk = resp.json()["id"]
        resp = self.client.patch(
            f"/api/departments/{pk}/",
            data='{"name": "风控合规部"}',
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["name"], "风控合规部")
        self.assertEqual(self.client.delete(f"/api/departments/{pk}/").status_code, 204)

    def test_cluster_crud(self):
        resp = self.client.get("/api/clusters/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["results"][0]["name"], "交易MySQL主库")

    def test_instance_create_encrypts_password(self):
        resp = self.client.post(
            "/api/instances/",
            data='{"name": "pay-master", "db_type": "mysql", "host": "10.0.0.1",'
                 ' "port": 3306, "cluster": 1, "username": "app_user"}',
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertNotIn("initial_password", resp.json())

        inst = DBInstance.objects.get(name="pay-master")
        self.assertIsNotNone(inst.encrypted_password)
        # 密文可解密且为 20 位强密码
        self.assertEqual(len(decrypt_password(inst.encrypted_password)), 20)
        # 凭证历史已记录
        self.assertEqual(InstanceCredential.objects.filter(instance=inst).count(), 1)

    def test_probe_api(self):
        inst = DBInstance.objects.create(
            name="pay-master", db_type=DBInstance.DbType.MYSQL,
            host="127.0.0.1", port=1, cluster=self.cluster,
        )
        resp = self.client.get(f"/api/instances/{inst.id}/probe/")
        self.assertEqual(resp.status_code, 502)
        self.assertFalse(resp.json()["reachable"])


class TasksTest(TestCase):
    def setUp(self):
        self.dep = Department.objects.create(name="交易平台部", code="trade")
        self.dep2 = Department.objects.create(name="风控部", code="risk")
        self.c1 = Cluster.objects.create(name="c1", department=self.dep)
        self.c2 = Cluster.objects.create(name="c2", department=self.dep)
        self.c3 = Cluster.objects.create(name="c3", department=self.dep2)
        DBInstance.objects.create(
            name="i1", db_type="mysql", host="h1", port=3306, cluster=self.c1,
            username="u",
        )
        DBInstance.objects.create(
            name="i2", db_type="mysql", host="h2", port=3306, cluster=self.c1,
            username="u",
        )
        DBInstance.objects.create(
            name="i3", db_type="redis", host="h3", port=6379, cluster=self.c2,
            username="u",
        )
        DBInstance.objects.create(
            name="i4", db_type="redis", host="h4", port=6379, cluster=self.c3,
            username="u", status=DBInstance.Status.OFFLINE,
        )

    def test_rotate_passwords(self):
        from core.tasks import rotate_all_instance_passwords

        result = rotate_all_instance_passwords()
        # 3 个在线实例被轮换，离线实例不轮换
        self.assertEqual(result["rotated"], 3)
        for inst in DBInstance.objects.filter(status=DBInstance.Status.ONLINE):
            self.assertIsNotNone(inst.last_rotated_at)
            self.assertEqual(
                InstanceCredential.objects.filter(instance=inst).count(), 1
            )
            self.assertEqual(len(decrypt_password(inst.encrypted_password)), 20)

    def test_daily_stats_idempotent(self):
        first = collect_daily_instance_stats()
        second = collect_daily_instance_stats()
        self.assertEqual(first["rows_written"], second["rows_written"])

        rows = DailyInstanceStat.objects.filter(stat_date=date.today())
        # 部门维度 2 行 + 部门集群维度 3 行
        self.assertEqual(rows.filter(cluster__isnull=True).count(), 2)
        self.assertEqual(rows.filter(cluster__isnull=False).count(), 3)

        dept_total = rows.get(department=self.dep, cluster=None)
        self.assertEqual(dept_total.instance_count, 3)

    def test_middleware_logs_request(self):
        from core.models import RequestLog

        self.client.get("/api/departments/")
        log = RequestLog.objects.latest("created_at")
        self.assertEqual(log.method, "GET")
        self.assertEqual(log.status_code, 200)
        self.assertGreaterEqual(log.duration_ms, 0)
