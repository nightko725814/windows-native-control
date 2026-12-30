import unittest
from visual_action_wait import wait_same_decision
class Stop(Exception):pass
class T(unittest.TestCase):
    def run_case(self,reasons,attempted=False,wait=.24):
        clock=[0];calls=[]
        def act():
            calls.append(1)
            if reasons:raise Stop(reasons.pop(0))
            return "sent"
        def snooze(x):clock[0]+=x
        def run():return wait_same_decision(act,lambda:attempted,Stop,wait,lambda:clock[0],snooze)
        return run,calls
    def test_animation_can_recur(self):
        run,calls=self.run_case(["Target patch changed; reobserve before acting"]*2)
        self.assertEqual(run(),"sent");self.assertEqual(len(calls),3)
    def test_never_retry_uncertain_input(self):
        run,calls=self.run_case(["Target patch changed; reobserve before acting"],True)
        with self.assertRaises(Stop):run()
        self.assertEqual(len(calls),1)
    def test_user_takeover_expiry_or_cancel_never_retried(self):
        for reason in ["Pointer moved after observation; yield to user","Observation expired; request a fresh frame","Stream terminated","Window identity or geometry changed; reobserve"]:
            run,calls=self.run_case([reason])
            with self.assertRaises(Stop):run()
            self.assertEqual(len(calls),1)
    def test_bounded(self):
        run,calls=self.run_case(["Target patch changed; reobserve before acting"]*20,wait=.16)
        with self.assertRaises(Stop):run()
        self.assertLessEqual(len(calls),3)
