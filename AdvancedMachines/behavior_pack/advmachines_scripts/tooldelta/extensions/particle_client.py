# coding=utf-8
"""Shared client particle creation and removal helpers."""
from ..cli import CF


def CreateEffectParticle(identifier, pos, rotation=(0, 0, 0)):
    return CF.CreateParticleSystem(None).Create(identifier, pos, rotation)


def RemoveEffectParticle(particle_id):
    return CF.CreateParticleSystem(None).Remove(particle_id)
