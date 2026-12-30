import unittest
from obstruction import relation
class Obstruction(unittest.TestCase):
    def test_foreign_is_never_owned(self):
        self.assertEqual(relation(2,1,10,lambda h:{1:10,2:11}.get(h),lambda h:1),'foreign')
    def test_same_process_unowned_is_not_authorized(self):
        self.assertEqual(relation(2,1,10,lambda h:10,lambda h:0),'same_process_other_window')
    def test_owned_chain(self):
        self.assertEqual(relation(3,1,10,lambda h:10,lambda h:{3:2,2:1}.get(h,0)),'owned_popup')
    def test_bad_chain(self):
        self.assertEqual(relation(2,1,10,lambda h:10,lambda h:2),'same_process_other_window')
    def test_target_and_missing(self):
        self.assertEqual(relation(1,1,10,lambda h:10,lambda h:0),'target')
        self.assertEqual(relation(0,1,10,lambda h:10,lambda h:0),'unresolved')
if __name__=='__main__':unittest.main()
