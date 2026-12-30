"""Small fixture checks for the two SMART formats and Linux mount traversal."""

import unittest

from drive_info import Drive, apply_smart, format_raw, parse_lsblk


class ParsingTests(unittest.TestCase):
    def test_lsblk_mounts_and_physical_disks(self):
        data = {"blockdevices": [
            {"name": "nvme0n1", "path": "/dev/nvme0n1", "type": "disk",
             "size": "500107862016", "model": "Example SSD", "tran": "nvme",
             "mountpoints": [None], "children": [
                 {"type": "part", "mountpoints": ["/"]},
                 {"type": "part", "mountpoints": ["/home"]}]},
            {"name": "loop0", "type": "loop", "mountpoints": ["/snap"]}]}
        drives = parse_lsblk(data)
        self.assertEqual(len(drives), 1)
        self.assertEqual(drives[0].mounts, ["/", "/home"])
        self.assertEqual(drives[0].size, 500107862016)

    def test_nvme_health_and_units(self):
        drive = Drive("/dev/nvme0n1")
        apply_smart(drive, {"model_name": "Example", "smart_status": {"passed": True},
                            "nvme_smart_health_information_log": {
                                "critical_warning": 0, "temperature": 42,
                                "available_spare": 95, "available_spare_threshold": 10,
                                "percentage_used": 29, "data_units_read": 1000,
                                "data_units_written": 2000, "power_cycles": 3671,
                                "power_on_hours": 5993}})
        self.assertEqual((drive.health, drive.health_percent, drive.temperature), ("good", 71, 42))
        self.assertAlmostEqual(drive.read_gb, 0.512)
        self.assertEqual(format_raw(drive.attributes[0].raw), "0000000000000000")
        self.assertEqual(format_raw(314, False), "314")

    def test_sata_threshold_and_raw(self):
        drive = Drive("/dev/sda")
        apply_smart(drive, {"smart_status": {"passed": True},
                            "ata_smart_attributes": {"table": [
                                {"id": 5, "name": "Reallocated_Sector_Ct", "value": 5,
                                 "worst": 5, "thresh": 10, "raw": {"value": 3}},
                                {"id": 9, "value": 98, "worst": 98, "thresh": 0,
                                 "raw": {"value": 5993}}]}})
        self.assertEqual(drive.health, "bad")
        self.assertEqual(drive.hours, 5993)
        self.assertEqual(drive.attributes[0].name, "Переназначенные сектора")
        self.assertTrue(drive.attributes[0].alarm)


if __name__ == "__main__":
    unittest.main()
