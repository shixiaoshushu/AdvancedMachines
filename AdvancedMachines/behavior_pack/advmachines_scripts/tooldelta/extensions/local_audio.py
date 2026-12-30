# coding=utf-8
from mod.client.extraClientApi import GetLocalPlayerId
from ..cli import CF, LEVEL_ID


def PlayLocalSoundLoop(sound_name, volume=1.0, pitch=1.0):
    """Play a client-local loop attached to the local player."""
    return CF.CreateCustomAudio(LEVEL_ID).PlayCustomMusic(
        sound_name, (0, 0, 0), volume, pitch, True, GetLocalPlayerId())


def StopLocalSound(sound_name):
    # Stop by name: StopCustomMusicById can fail within seven frames of starting.
    return CF.CreateCustomAudio(LEVEL_ID).StopCustomMusic(sound_name, 0)
