import json
import unittest
from unittest.mock import patch
from subprocess import CompletedProcess

from backend import smart
from drive_info import Drive,apply_smart,temperature_limits,temperature_state,format_raw,self_test
from history import History,identity,report


def ata(*rows):
    return apply_smart(Drive("/dev/sda"),{"smart_status":{"passed":True},
        "ata_smart_attributes":{"table":list(rows)}})


def output(data, status=0):
    return CompletedProcess([],status,json.dumps(data),"")


class Diagnostics(unittest.TestCase):
    def test_partial_nvme(self):
        d=apply_smart(Drive("/dev/nvme0n1"),{"nvme_smart_health_information_log":
            {"temperature":41,"power_cycles":0,"power_on_hours":0}})
        self.assertEqual((d.health,d.hours,d.cycles),("unknown",0,0))

    def test_missing_raw(self):
        d=ata({"id":194})
        self.assertIsNone(d.temperature)
        self.assertEqual(format_raw(d.attributes[0].raw),"—")
        self.assertEqual(temperature_state(d),"unknown")

    def test_sector_warnings(self):
        for number,name in [(5,"Reallocated_Sector_Ct"),(197,"Current_Pending_Sector"),
                            (198,"Offline_Uncorrectable")]:
            self.assertEqual(ata({"id":number,"name":name,"raw":{"value":3}}).health,"caution")
            self.assertEqual(ata({"id":number,"name":"Vendor_Specific","raw":{"value":3}}).health,"good")

    def test_life(self):
        self.assertEqual(ata({"id":231,"name":"SSD_Life_Left","value":33}).health_percent,33)
        self.assertIsNone(ata({"id":231,"name":"Unknown","value":33}).health_percent)

    def test_selftest_log(self):
        d=apply_smart(Drive("/dev/sda"),{"ata_smart_self_test_log":{"standard":{"table":[
            {"type":{"string":"Short"},"status":{"string":"Passed"},"lifetime_hours":3}]}}})
        self.assertEqual(d.tests,[[3,"Short","Passed"]])

    def test_thresholds(self):
        d=Drive("/dev/sda",rpm=0,temperature=66)
        self.assertEqual(temperature_limits(d),(55,70))
        d.limits=(60,80)
        d.temperature_trip=62
        self.assertEqual(temperature_limits(d),(57,62))
        self.assertEqual(temperature_state(d),"bad")

    @patch("backend.run")
    def test_usb_retry(self,run):
        run.side_effect=[output({},2),output({"smart_status":{"passed":False}},8)]
        r=smart("smartctl","/dev/sda",True)
        self.assertEqual(r["mode"],"sat")
        self.assertFalse(r["data"]["smart_status"]["passed"])

    @patch("backend.run")
    def test_standby(self,run):
        run.return_value=output({"smartctl":{"messages":[{"string":"Device is in STANDBY"}]}},3)
        self.assertTrue(smart("smartctl","/dev/sda",True,True)["skip"])
        self.assertEqual(run.call_count,1)
        self.assertIn("standby,3",run.call_args[0][0])

    @patch("drive_info.privileged",return_value=False)
    @patch("drive_info.binary",return_value="smartctl")
    @patch("backend.run")
    def test_identity_before_test(self,run,*unused):
        run.return_value=output({"serial_number":"other"})
        with self.assertRaises(ValueError):
            self_test(Drive("/dev/sda",serial="abc"),"short")
        self.assertEqual(run.call_count,1)
        for action in ("short","long"):
            run.side_effect=[output({"serial_number":"abc"}),output({})]
            self.assertTrue(self_test(Drive("/dev/sda",serial="abc"),action)["ok"])
            self.assertEqual(run.call_args[0][0][-3:],["-t",action,"/dev/sda"])

    @patch("backend.run")
    def test_smartctl_four(self,run):
        reason = "Read SMART Self-test Log failed: Function requires admin rights"
        run.return_value=output({"smartctl":{"output":[reason]}},4)
        result=smart("smartctl","/dev/sda",test="short")
        self.assertFalse(result["ok"])
        self.assertIn("--json=o",run.call_args[0][0])
        self.assertEqual((result["code"],result["message"]),(4,reason))
        self.assertEqual(run.call_count,1)

    @patch("backend.run")
    def test_diagnostics_blocks(self,run):
        for line,block in [("Self-tests not supported","unsupported"),
                           ("Limited functionality due to missing admin rights","admin")]:
            run.return_value=output({"smartctl":{"output":[line]}})
            entry=smart("smartctl","/dev/sda")
            self.assertEqual(apply_smart(Drive("/dev/sda"),entry["data"]).test_block,block)

    @patch("drive_info.privileged",return_value=False)
    @patch("drive_info.binary",return_value="smartctl")
    @patch("backend.run")
    def test_no_duplicate_test(self,run,*unused):
        run.return_value=output({"serial_number":"abc","nvme_self_test_log":{
            "current_self_test_operation":{"value":1}}})
        self.assertEqual(self_test(Drive("/dev/sda",serial="abc"),"long"),{"block":"running"})
        self.assertEqual(run.call_count,1)

    def test_events(self):
        h=History(":memory:")
        d=ata({"id":199,"name":"UDMA_CRC_Error_Count","raw":{"value":3}})
        h.record([d])
        d=ata({"id":199,"name":"UDMA_CRC_Error_Count","raw":{"value":5}})
        h.record([d])
        self.assertEqual(h.rows(identity(d),1)[-1][-1],"C7 +2, good → caution")
        self.assertEqual(h.record([]),[("-","/dev/sda")])
        self.assertEqual(h.record([d]),[("+","/dev/sda")])
        h.db.close()

    def test_crc_change_only(self):
        def sample(n):
            return ata({"id":199,"name":"UDMA_CRC_Error_Count","raw":{"value":n}})
        h=History(":memory:")
        for value,level,delta in [(18325,"good",0),(18325,"good",0),(None,"good",0),
                                  (18327,"caution",2),(18327,"good",0),(0,"good",0),(1,"caution",1)]:
            d=sample(value)
            h.record([d])
            self.assertEqual((d.health,d.crc_delta),(level,delta))
        d=sample(2)
        d.health="bad"
        h.record([d])
        self.assertEqual(d.health,"bad")
        d=ata({"id":199,"name":"Vendor_Specific","raw":{"value":7}})
        h.record([d])
        self.assertEqual(d.health,"good")
        h.db.close()

    @patch("drive_info.privileged",return_value=False)
    @patch("drive_info.query_smart")
    @patch("drive_info.windows_disks")
    @patch("drive_info.os")
    def test_unknown_usb(self,os_mock,listing,query,privileged):
        from drive_info import discover_drives
        os_mock.name="nt"
        listing.return_value={"blockdevices":[{"type":"disk","path":"/dev/pd4","tran":"usb"}]}
        query.return_value={"error":"/dev/pd4: Unknown USB bridge [0x0951:0x1666]"}
        d=discover_drives()[0]
        self.assertEqual(d.health,"unknown")
        self.assertTrue(d.usb_no_smart)
        self.assertNotIn("bridge",d.error)
        query.return_value={"error":"Permission denied"}
        self.assertEqual(discover_drives()[0].error,"Permission denied")

    def test_export(self):
        self.assertIn("&lt;disk&gt;",report(["<disk>"],"html"))
        self.assertIn("'=5",report(["Disk: =5"],"csv"))
        self.assertEqual(report(["a","b"],"txt"),"a\nb")

class DeviceDetails(unittest.TestCase):
    @patch("app.restart_elevated")
    @patch("app.can_elevate")
    def test_startup_access(self, available, launch):
        from app import request_startup_access
        available.return_value=False
        self.assertFalse(request_startup_access([]))
        available.return_value=True
        self.assertFalse(request_startup_access(["--check"]))
        launch.assert_not_called()
        launch.return_value=True
        self.assertTrue(request_startup_access(["--tray"]))
        launch.assert_called_once_with(tray=True)
        launch.reset_mock()
        launch.return_value=False
        self.assertFalse(request_startup_access([]))
        launch.assert_called_once_with(tray=False)

    def test_ata_capabilities(self):
        from backend import identify_words
        words=identify_words(["  76   -   0x010e   SATA","83 - 0x4008","86 - 0x0008",
                              "87 - 0x4000","78 - 0x0100","79 - 0x0100","169 - 0x0001"])
        d=apply_smart(Drive("/dev/pd0", interface="IDE"), {
            "_identify":words, "sata_version":{"string":"SATA 3.2"},
            "rotation_rate":7200,"interface_speed":{
                "current":{"bits_per_unit":100000000,"units_per_second":30,"sata_value":2},
                "max":{"bits_per_unit":100000000,"units_per_second":60,"sata_value":14}}})
        self.assertEqual((d.interface,d.transfer,d.rpm),("SATA","SATA/300 | SATA/600",7200))
        self.assertEqual(d.capabilities["APM"],"Включено")
        self.assertEqual(d.capabilities["AAM"],"Не поддерживается")
        for key in ["APM","NCQ","TRIM","DevSleep"]:
            self.assertIn(key,d.features)

    def test_limited_sata(self):
        d=apply_smart(Drive("/dev/pd0",interface="SATA"),{
            "_limited":True,"trim":{"supported":False},"device":{"protocol":"ATA"}})
        self.assertEqual(d.interface,"SATA")
        self.assertEqual(d.capabilities["TRIM"],"Нет данных")
        self.assertEqual(d.capabilities["NCQ"],"Нет данных")
        self.assertIsNone(d.rpm)

    def test_nvme_commands(self):
        d=apply_smart(Drive("/dev/nvme0n1"),{
             "nvme_optional_admin_commands":{"self_test":False},
             "nvme_optional_nvm_commands":{"dataset_management":True}})
        self.assertIn("DSM",d.features)
        self.assertNotIn("Self-test",d.features)
        self.assertNotIn("APM",d.capabilities)
