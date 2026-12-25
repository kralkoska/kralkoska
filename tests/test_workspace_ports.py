import threading
import unittest
from unittest.mock import MagicMock,patch
from workspace_ui import TabSet, TITLES
from port_scan import parse_ports,validate_target,scan_ports
from main import App

ADAPTERS=[{"ip":"192.168.1.4","network":"192.168.1.0/24","name":"Ethernet"}]

class TabTests(unittest.TestCase):
    def test_home_pinned_unique_navigation(self):
        t=TabSet()
        self.assertTrue(t.open("live"));self.assertTrue(t.open("ports"))
        self.assertFalse(t.open("live"));self.assertEqual(t.keys,["home","live","ports"])
        self.assertFalse(t.close("home"));self.assertTrue(t.close("live"));self.assertEqual(t.active,"home")
        self.assertTrue(t.close("ports"));self.assertEqual(t.active,"home")
    def test_all_modules_can_open(self):
        t=TabSet()
        for key in TITLES:t.open(key)
        self.assertEqual(len(t.keys),len(TITLES))
        with self.assertRaises(ValueError):t.open("bogus")
    def test_switch_keeps_live_and_playback_sessions(self):
        a=App.__new__(App);a.tabs=TabSet();a.tab_frames={};a.page="";a.stage=MagicMock();a.build_module=MagicMock();a.tab_strip=MagicMock()
        a.engine=MagicMock();a.cancel_tour=MagicMock();a.stop_all=MagicMock();a.stop_local=MagicMock();a.refresh_ports=MagicMock();a.show_playback_mode=MagicMock()
        with patch("main.tk.Frame",side_effect=lambda *args,**kwargs:MagicMock()):
            a.switch("home");self.assertEqual(a.page,"home")
            a.switch("live");first=a.tab_frames["live"]
            a.switch("playback");a.switch("ports");a.switch("live")
            self.assertIs(a.tab_frames["live"],first)
            a.engine.set_active_container.assert_called_with(first)
            a.stop_all.assert_not_called();a.stop_local.assert_not_called()
            a.switch("files");a.show_playback_mode.assert_called_once_with("files")
            a.close_tab("live");a.stop_all.assert_called_once()
            self.assertNotIn("live",a.tab_frames)
            a.close_tab("playback");a.stop_local.assert_called_once()
class PortTests(unittest.TestCase):
    def test_parse_ports(self):
        self.assertEqual(parse_ports("80,443,554,553-555,80"),[80,443,553,554,555])
        for value in ("0","65536","1-257","9-8","a","1,,2",""):
            with self.subTest(value=value),self.assertRaises(ValueError):parse_ports(value)
    def test_scope(self):
        self.assertEqual(validate_target("192.168.1.4","192.168.1.0/24","192.168.1.10",ADAPTERS),"192.168.1.10")
        for value in ("8.8.8.8","192.168.2.7","192.168.1.4","192.168.1.255","localhost","192.168.1.0/24"):
            with self.subTest(value=value),self.assertRaises(ValueError):validate_target("192.168.1.4","192.168.1.0/24",value,ADAPTERS)
    def test_mocked_scan_no_real_network(self):
        calls=[];results=[];token=threading.Event()
        def checker(interface,host,p):
            calls.append((interface,host,p));return p,"Açık",3
        scan_ports("192.168.1.4","192.168.1.0/24","192.168.1.10",[554,80],token,results.append,ADAPTERS,checker)
        self.assertEqual(sorted(p for _,_,p in calls),[80,554]);self.assertEqual(len(results),2)
        token.set();calls.clear();scan_ports("192.168.1.4","192.168.1.0/24","192.168.1.10",[80],token,results.append,ADAPTERS,checker);self.assertEqual(calls,[])
if __name__=="__main__":unittest.main()
