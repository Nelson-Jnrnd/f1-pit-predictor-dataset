"""Constructed access-control fixtures; never open historical target payloads."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import data as d

class AccessGuards(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.cache=Path(self.temp.name)
        self.partition=copy.deepcopy(d.read_json(d.DEFAULT_CACHE/'partition.json')['partition'])
        d.atomic_json(self.cache/'partition.json',{'partition':self.partition})
        seals={}
        for race in self.partition:
            rid=d.require_race(race)
            d.atomic_json(self.cache/rid/'features-seal.json',{'features_sha256':'feature-fixture'})
            seals[rid]=d.sha(self.cache/rid/'features-seal.json')
        self.complete={'partition_sha256':d.sha(self.cache/'partition.json'),'features_seals':seals,'target_payloads_opened':False}
        d.atomic_json(self.cache/'feature-build-complete.json',self.complete)
        self.race=next(r for r in self.partition if r['season']==2019)
        self.entries=[]
        for a in d.ARMS:
            for s in d.SEEDS:
                p=self.cache/f'{a}-{s}.json';d.atomic_json(p,{'fixture':True})
                self.entries.append({'arm':a,'seed':s,'forecast_path':str(p),'sha256':d.sha(p)})
        self.seal={'race_id':d.race_id(self.race),'features_sha256':'feature-fixture','entries':self.entries}
        self.path=self.cache/'race-seal.json';d.atomic_json(self.path,self.seal)
    def check_seal(self):
        return d._validate_forecast_seal(self.cache,self.race,self.path,d.ARMS,d.SEEDS)
    def test_complete_passes(self):
        d.require_complete_features(self.cache)
        self.assertEqual(len(self.check_seal()['entries']),18)
    def test_missing_global_build_prevents_target_access(self):
        (self.cache/'feature-build-complete.json').unlink()
        with patch.object(d,'archive_json',side_effect=AssertionError('target access forbidden')) as reader:
            with self.assertRaises(FileNotFoundError):
                d.load_labels(self.cache,self.race,purpose='VALIDATE',fold=2019,cutoff=self.race['date'],forecast_seal=self.path,arms=d.ARMS,seeds=d.SEEDS)
            reader.assert_not_called()
    def test_incomplete_global_build_rejected(self):
        self.complete['features_seals'].pop(next(iter(self.complete['features_seals'])))
        d.atomic_json(self.cache/'feature-build-complete.json',self.complete)
        with self.assertRaises(ValueError):d.require_complete_features(self.cache)
    def test_changed_global_seal_rejected(self):
        d.atomic_json(self.cache/d.require_race(self.race)/'features-seal.json',{'changed':True})
        with self.assertRaises(ValueError):d.require_complete_features(self.cache)
    def test_bad_feature_binding_prevents_target_access(self):
        self.seal['features_sha256']='wrong';d.atomic_json(self.path,self.seal)
        with patch.object(d,'archive_json',side_effect=AssertionError('target access forbidden')) as reader:
            with self.assertRaises(ValueError):
                d.load_labels(self.cache,self.race,purpose='VALIDATE',fold=2019,cutoff=self.race['date'],forecast_seal=self.path,arms=d.ARMS,seeds=d.SEEDS)
            reader.assert_not_called()
    def test_missing_duplicate_unregistered_combinations(self):
        for entries in (self.entries[:-1],self.entries[:-1]+[self.entries[0]]):
            self.seal['entries']=entries;d.atomic_json(self.path,self.seal)
            with self.assertRaises(ValueError):self.check_seal()
        with self.assertRaises(ValueError):d._validate_forecast_seal(self.cache,self.race,self.path,tuple('X'+a for a in d.ARMS),d.SEEDS)
    def test_unregistered_cutoff_rejected_before_target_access(self):
        with patch.object(d,'archive_json',side_effect=AssertionError('target access forbidden')) as reader:
            with self.assertRaises(ValueError):
                d.load_labels(self.cache,self.race,purpose='TRAIN',fold=2019,cutoff='2019-12-31')
            reader.assert_not_called()
    def test_training_current_validation_race_rejected(self):
        with patch.object(d,'archive_json',side_effect=AssertionError('target access forbidden')) as reader:
            with self.assertRaises(ValueError):
                d.load_labels(self.cache,self.race,purpose='TRAIN',fold=2019,cutoff=self.race['date'])
            reader.assert_not_called()
    def test_payload_tamper_rejected(self):
        Path(self.entries[0]['forecast_path']).write_text('changed')
        with self.assertRaises(ValueError):self.check_seal()
    def test_failure_hash_checked(self):
        item=self.entries[0];item['failure_path']=item.pop('forecast_path')
        d.atomic_json(self.path,self.seal);self.check_seal()
        Path(item['failure_path']).write_text('changed')
        with self.assertRaises(ValueError):self.check_seal()

if __name__=='__main__':unittest.main()
