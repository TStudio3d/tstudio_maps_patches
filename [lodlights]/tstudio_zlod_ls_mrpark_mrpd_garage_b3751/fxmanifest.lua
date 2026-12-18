fx_version 'cerulean'
games { 'gta5', 'gta5enhanced' }
this_is_a_map 'yes'

author 'TStudio'
description 'LOD lights for tstudio_legionsquare, tstudio_missionrow_park, tstudio_mrpd, tstudio_legionsquare_garage (game build 3717 and newer). Started automatically by tstudio_zmapdata - do not ensure it in server.cfg.'
version '1.0.0'

-- Read by tstudio_zmapdata/server/patch_loader.lua: which game builds this set is for.
tstudio_lodlight_build 'b3751'

dependencies {
    '/gameBuild:3717',
}
