from unittest import TestCase
from sources import stage
class StageTests(TestCase):
    def setUp(self):
        self.body='16357 від 30.12.2026<th>Дати та стан проходження:</th><th>Опрацьовується в комітеті</th>'
        self.item={'number':'16357','registered':'2026-12-30'}
    def test_extract(self):
        self.assertEqual(stage(self.body,self.item),'Опрацьовується в комітеті')
    def test_identity(self):
        self.assertRaises(ValueError,stage,self.body,dict(self.item,number='19000'))
    def test_unavailable(self):
        self.assertRaises(ValueError,stage,self.body.split('<th>')[0],self.item)
