#!Python
# ===================================================================
#ScriptName     PACEtomo
# Purpose:      Runs parallel dose-symmetric tilt series on many targets with geometrical predictions using the first target as tracking tilt series.
#               Make sure to run selectTargets script first to generate compatible Navigator settings and a target file.
#               More information at http://github.com/eisfabian/PACEtomo
# Author:       Fabian Eisenstein
# Created:      2021/04/16
# Revision:     v1.10.6
# Last Change:  2026/11/26: restored freeStartTilt (removed on 2026/10/29) and set previewAli back to True. Both were present in the last known-stable version (4ec8c09) and their absence is the most likely cause of the reported "target drifting out of the field of view" during acquisition. freeStartTilt takes startTilt, startTilt - step and startTilt + step as the first three exposures so the first branch switch happens at the smallest angles (2 * step), when both early branches still align to the startTilt reference - without it the first large branch switch starts from the unverified startTilt setpoint and the accumulated error carries into every following tilt. previewAli = True re-enables aligning the first Record image to the saved Preview reference at the start tilt, which is the anchor every other image is chained to. The tilt scheme logger (tiltSchemeOrder/logTiltScheme) and the recovery-path branch-loop bookkeeping (loopOffset/loopImg/loopSubstep and the re-take of the initial exposures) now account for freeStartTilt again.
#               2026/10/31: removed the STOP detection marker entirely. It wrote the run directory into the persistent variable PACEtomoRunning at the start of every run and cleared it at the end, and a leftover marker at the next start was taken as proof that the previous run had been STOPped - the batch was then ended with EndAcquireAtItems. In a real run that fired on a group whose predecessor had ended perfectly normally (the ZLP refinement succeeded and the series completed), so the batch stopped after the first group. The design cannot work: the marker distinguishes nothing, because any early exit - a STOP, but equally a crash, an abort, a SerialEM restart, or simply a run that ended in a way that skipped the cleanup - leaves the same trace, and the response to a false positive is to kill every remaining group. A missed STOP only costs one unwanted group, which End Nav in the Camera & Script panel handles properly anyway, so the marker is gone: no setRunMarker, clearRunMarker or checkInterruptedRun, and no PACEtomoRunning. If a stale PACEtomoRunning variable exists from an older version it is now simply ignored. To stop a batch, use End Nav.
#               2026/10/31: the unconditional flash before the first group is gone - flashInterval alone decides, in every run. One run of this script is one target group, and a group is often repeated within minutes for reasons that have nothing to do with time: a STOP and a new Acquire at Items after noticing a wrong setting, re-collecting a single group, a crash and restart. Flashing on each of those wears the FEG tip for no benefit, since only minutes have passed. The only remaining exception is the very first flash ever, when PACEfegTime does not exist yet and the age of the emission is genuinely unknown; after that the interval rules. checkColdFEG() lost its firstGroup parameter, and a Krios that is not advised to flash now logs that every time, so "not advisable" is never silent.
#               2026/10/31: autofocus no longer saves frames at ANY of its call sites. Only the fine Z correction disabled frame saving; the per-group focus correction in Tilt(), the full autofocus that sets focus0 before the tilt section, and measureGeo all ran autofocus with the Record set's normal frame saving, so every focus image they take was written to the frame folder - dozens of exposures per series, none of which is data and none of which anything ever reads. disable_record_frame_saving() is now the general disable_frame_saving(area), each call site wraps its autofocus in try/finally and restores the camera set afterwards, and the old name is kept as an alias. This matters more with trackInView, where the tracking target acquires in View but still autofocuses in Record - without this, the tracking target's series would still write frames for every focus correction even though its data frames are off.
#               2026/10/31: the FEG flash was moved a second time, to the very start of the run before the first image is taken. The previous placement was at the start of the target group but still AFTER the fresh-run Tilt(startTilt) call, which takes the group's first image - so the flash landed inside the first tilt series, on an emission the start-tilt anchor had already been acquired with. Every other image is chained to that anchor, and the group's first image is the worst possible one to have on the old emission. It now sits right after the run file is created, before ### Initial actions, so both the fresh-run and the resumed-run paths pass through it before any exposure.
#               2026/10/31: the FEG flash moved from the end of each tilt series to the start of each target group, and flashInterval now defaults to 1 h. One run of this script is one target group (one Acquire at Items pass), so flashing there means every tilt series in the group is acquired under one emission - the old hook ran at the end of the i-loop, i.e. between two targets of the same group, so a flash there changed the emission for the targets that followed it. The first group of a fresh run is flashed unconditionally (an emission that has been sitting for an unknown time should not start a series); a resumed run only flashes when the interval is up, since it continues an acquisition that already began. On a Krios the interval is still not used - SerialEM's FlashingAdvised decides, because a flash that is not advisable cannot be forced there - and checkColdFEG now logs the skip so "no flash" is distinguishable from "not reached". fegSettleTime 5 -> 3 min; with the flash at the group start and the ZLP refinement at the group end, that much settling normally happens inside the acquisition anyway. The dewar-refill flash in checkFilling is unchanged.
#               2026/10/31: two new options, both off by default so the classic scheme is untouched. (1) trackInView acquires the tracking target (target 1) in the View low dose area instead of Record. The tracking target exists to be tracked, not to be reconstructed: View has the larger field of view, so the same specimen movement is a smaller fraction of the frame and the correlation is far less likely to run out of overlap, and the same image shift is a smaller fraction of the View frame. Everything that followed the target's area implicitly now follows it explicitly (setTrack/resetTrack use a new trackArea(), the minCounts check uses the target's own exposure, resetISAlignToLimit measures in the target's area because ReportImageShift is area-adjusted), and the parts that only make sense for a Record series are skipped for it: the Preview (tgtfile) reference is not aligned to (a Record-mag image of another area is the unreliable cross-mag match this mode avoids - the saved View reference is the anchor), previewAli Pv2V and the Preview verification are skipped, CtfFind/Ctfplotter and refineGeo are skipped (the defocus search range comes from the Record settings, so a View fit is meaningless and a bad value would overwrite z0 for every target). Per its stated purpose the tracking series keeps its .mrc - it is the alignment chain and the resume anchor - but frame saving is turned off for it, and delFinalStack never deletes it since without frames there would be nothing to regenerate it from. trackInView is not overridden for a defocus task: autofocus and acquisition are separate exposures, so the tracking target's focus is measured in Record at its own position (G -1 -1 / G 1 -1) while its tilt series is still acquired in View. What is skipped for it is CTF fitting and refineGeo, whose search range comes from the Record defocus settings and does not apply to a View image. Separately, every autofocus that is meant to measure at the tracking target now passes #A = -1 (Record area): the bare G(-1) or G() would focus with the Focus area (F) conset, a DIFFERENT position on the specimen, which was wrong for the group focus correction in Tilt(), for the full autofocus that sets focus0, and for measureGeo where the image shift had just moved to a geometry point. (2) viewPasses (default 2) makes every switchAli View alignment iterate: each pass after the first takes a NEW View image from the corrected position and aligns that, because re-aligning the same image would impose the same correction twice. The first pass brings the target into the field, the second measures what the first left over, which is the cheap robustness win at the branch switch where the stage has just swung from the far end of the other branch.
#               2026/10/31: the target centring at the start tilt now gets several refining attempts instead of one retry, so a marginally failed target is not skipped over a reference match that a second look would have fixed. New setting tgtAlignTries (default 5) is the attempt count, and tgtAlignTol is now only a stopping criterion: meeting it ends the attempts early, missing it buys another one, and only running out of attempts skips a data target (the tracking target only warns). The old loop had a single hardcoded retry that RESET the image shift to the nominal setpoint and re-applied the target shift before aligning again, which threw away the correction that had just been measured - AlignTo reports the residual of the image it is given, so the retry re-measured essentially the same number and could only ever help by luck. Now the best attempt is kept and every subsequent attempt restarts from it, so the alignment refines and a wandering correlation cannot drag the target away from the closest position already reached; if nothing reaches the tolerance, the best attempt is restored before the target is marked for skipping. The tracking-target verification before the acquisition uses the same attempt count (it had its own hardcoded 2) and already refined this way.
#               2026/10/30: three defaults were retuned on scope and are now the script defaults: maxDefocus -4 -> -5 (deeper high end of the per-target defocus range), delayTilt 0.3 -> 1 s (more drift settling after every tilt move, which the higher-tilt drift made worthwhile) and tgtAlignTol 800 -> 1200 nm (the target centring during setup is accepted at a larger residual, so fewer targets are skipped for a reference-image match that is only marginally worse than the tolerance). With these the acquisition was verified stable on scope. The settings block was also re-aligned: every comment starts in the same column and the leftover tabs are gone, so the block can be diffed by eye.
#               2026/10/30: added a DESIGN CONTRACTS block after the settings, recording the two rules this script has violated before with a quiet failure that looked like a physics problem: (1) a correction that repairs a shared offset is propagated to everything that shares it, unconditionally - withholding it leaves target 1 on its reference and every other target off by exactly that amount, so a poor-but-consistent alignment is better than a split - and a suspicious correction is reported, never dropped; the only legitimate restriction is the branch, because each branch is anchored separately; (2) alignTo() is a same-magnification command and must never be routed to AlignBetweenMags, because every call site compares images of the same low dose area and SerialEM rejects that command for same-mag/same-camera images. Both were violations of exactly these contracts (the gated switchAli propagation, and the upstream v1.9.3 routing in alignTo). The README has a matching "Design notes for maintainers" section.
#               2026/10/30: two fixes for problems seen in a real run. (1) Pressing STOP in the Camera & Script panel stopped only the current target group and the Navigator went on with the next one, because SerialEM ends just that item and continues the pass. A Python script gets no hook for STOP (OnStopCallFunc is not available from Python, and STOP kills the script thread, so nothing runs afterwards), so the interruption is now detected at the START of the next run: a persistent marker is set while a run is in progress and emptied when it finishes normally, and a marker still holding this directory means the previous run was stopped - the Navigator acquisition is then ended with EndAcquireAtItems(1) so the batch really stops. The marker carries the directory, so a STOP in an unrelated session does not kill another one. (2) alignTo no longer routes to AlignBetweenMags. That routing came in with upstream v1.9.3 and fired on a >10% pixel-size difference alone, but every one of its call sites compares images of the SAME low dose area, and SerialEM rejects AlignBetweenMags for same-mag/same-camera images ("the reference image must have a larger field of view than the other in both dimensions"). The pixel-size difference it reacted to was not a magnification difference at all - the virtual references of PACEtomo_targetsFromMontage report a pixel size that is off by more than 10% - so every alignment produced two script errors and a warning before falling back to the AlignTo it should have called directly. The helper is back to the plain sem.AlignTo it was before v1.9.3; the two real cross-magnification alignments (Preview to View) call AlignBetweenMags directly and are unaffected.
#               2026/10/30: switchAli propagated NOTHING for view-only targets files, which is the common case. The propagation was gated on the tracking target having a Preview reference; with PACEtomo_targetsFromMontage (onlyView) the targets file has only viewfile entries, so the gate always tripped and the re-anchor corrected the tracking target alone - every data target stayed at the un-corrected position, off by the exact amount the tracking target was corrected. The propagation is now unconditional again, as in the version this behaviour was validated on: the re-anchor correction belongs to the whole group, because every target's image shift is chained to the tracking target's. It is not withheld either when the reference match misses tgtAlignTol, since dropping it would leave the tracking target and the data targets at DIFFERENT positions - a poor but consistent alignment is better, so a bad match is now reported instead. The propagation is limited to the branch that was just anchored (pn): each branch is anchored separately and each anchor measures that branch's own setpoint, so also shifting the other branch would overwrite a value it measured independently. A correction larger than imageShiftLimit is reported as a probable bad match but still propagated.
#               2026/10/29: switchAli now re-anchors the tracking target on the first image of BOTH branches, not only at the branch change. The old hook fired on `pn != prevPn`, and the positive branch's previous tilt is the start tilt itself, so +step was never re-anchored: its first image started from the setpoint inherited from the 0 deg alignment and nothing checked it, while -step was re-anchored against the saved references. In the logs this is the branch asymmetry (the positive branch accumulating several times the alignment error of the negative one over the same range, z0 running to 14 um where the negative branch stayed flat). The hook is now keyed on "this branch has not been anchored yet" (anchoredPns), runs before the tilt section so the stage still takes its normal backlash approach, and skips the extra startTilt verification when the branch continues directly from the startTilt image (the plus branch), where that setpoint was just established. reanchorTrackingAtSwitch was renamed to reanchorTracking and gained verifyAtStart for that.
#               2026/10/29: two hardware defaults were changed for this stage: slowTilt is on, so the positive branch gets the same backlash approach (one step back, then to the tilt) that the negative branch always does, and imageShiftLimit is back at SerialEM's own 15 um instead of raising the property to 20 um. Targets whose image shift would exceed imageShiftLimit - alignLimit are skipped during target setup, so the second change moves that cut-off from 19.5 um to 14.5 um.
#               2026/10/29: saving the log can no longer stall an unattended run (new helper saveLog): SaveLog() without a filename asks the user for one when no log file is defined yet, which in the middle of an Acquire at Items pass stops the batch. It now saves to the defined file if there is one, and otherwise to "<curDir>/<YYYYmmdd_HHMMSS>_PACEtomo_v<version>.log" (the ".log" is passed explicitly because SaveLog strips an extension before appending its own). Used at the end of a run and in the ZLP abort path.
#               2026/10/29: the fine Z correction always measures in the Record low dose area at standard focus (EucentricFocus), and on the way out sets standard focus AGAIN while still in R, then switches to V - in that order, so the View area's low dose defocus offset applies on top of standard focus instead of being shifted with it. It no longer restores the previous focus with SaveFocus/RestoreFocus (that restore would also fire when the script ends and undo the standard focus), and the View camera-area switch of the block was dropped since it no longer acquires in V. The fine Z autofocus loop always disables Record frame saving (the manageFineZFrames setting is gone); fixed the call, which passed the frame-saving value as #D (dose fractionation, a required argument) instead of #S, so it never turned frame saving off and forced dose fractionation on - now SetDoseFracParams("R", 0, 0) and the Record set is restored with RestoreCameraSet("R")
#               2026/10/29: removed freeStartTilt and swingBreakAngle (the helper tiltToBreaks is gone, Tilt() tilts with a single move again as in v1.9.3, and the fresh-run and recovery paths are back to the plain startTilt-based sequence). Targets files that set these names now log "variable does not exist" and ignore them. NOTE: freeStartTilt was RESTORED on 2026/11/26 (v1.10.6) after the removal was found to reintroduce off-target drift; only swingBreakAngle stays removed.
#               2026/10/29: retuned the defaults for this setup (defocus range, settle delays, alignment tolerances, slit criteria, session/hardware flags) and corrected the viewAli comment: viewAli does NOT require previewAli, the initial alignment block runs when either of them is set. README settings table updated to match the script values.
#               2026/10/29: the log line before the final tilt approach said "Walking to start tilt", but the two fixed moves (startTilt - step, then startTilt) are not a walk - they are the backlash move, which brings the stage to the start tilt from below so its backlash is taken out. Renamed to "Backlash approach to start tilt".
#               2026/10/29: the tilt scheme is now logged at the start of the data collection (new helpers tiltSchemeOrder/logTiltScheme): the full angle order, the number of images and where each branch ends, computed from the same loop parameters as the acquisition. The per-image lines during the run only show the current angle, so this is where the whole sequence can be checked at a glance. A resumed run logs the position it resumes at instead of a predicted remainder, because its order is rebuilt from the saved run file and the measured tilts.
#               2026/10/29: realignTo no longer runs the Preview-to-View (Pv2V) alignment unconditionally. It ran whenever the tracking target had a View reference but no Preview reference (i.e. for every view-only targets file), even with previewAli = False, and it OVERWROTE the alignment that had just been made to the saved View reference with a cross-magnification match that is much less reliable (in the logs: 404 nm vs 461 nm, and one case where AlignBetweenMags hit the end of its search range, reported 979 nm and pushed the image shift to 3.76 um). Since the tracking target is the one target that is not re-aligned in the target setup loop (i != 0), that error became the anchor for every following tilt. The branch is now gated on previewAli, so with previewAli = False the tracking target keeps the result of the saved-View alignment, exactly like the data targets. Also removed an unused low_dose_area assignment.
#               2026/10/29: fixed what switchAli propagates. The correction was computed as ReportImageShift() minus the branch setpoint, but the setpoint comes from the startTilt context while the reading is taken at the switch tilt, so the difference mixed the re-anchor correction with the tilt-induced specimen movement - the latter is already covered per target by calcSSChange in Tilt() and was therefore counted twice (in the logs the X component did not match the sum of the two applied alignments: -67 nm vs +270 nm propagated). The baseline is now read right after the setpoint is applied, in the same context, so dIS contains only what the alignments added. It is also propagated to the branch that is about to be acquired only (both branches were shifted before, including the one already collected), and only when it can be trusted: a re-anchor that missed tgtAlignTol is dropped instead of spread over every target, and with no Preview reference the anchor error is a self-check against the same View that was just used, so its correction is not propagated at all.
#               2026/10/29: the tracking target is now verified against its saved View reference at the start tilt, right before the acquisition (the data targets already get this in the setup loop, which skips i = 0). Up to two attempts, residual compared with tgtAlignTol, with a warning that spells out that every target inherits the offset if it does not converge. Previously the only check was the unguarded alignment in realignTo, which logged its residual but never acted on it, so a badly centred tracking target went unnoticed into the whole tilt series.
#               2026/10/15: fixed the switchAli re-anchor taking the View at the start tilt with the image shift left over from the last data target of the previous branch (reanchorTrackingAtSwitch did not set the image shift before the View), which put the View off the tracking area and produced a large, then propagated, alignment error
#               2026/09/30: realignToItem now selects the realignment method in the recovery path as well (it previously always used SerialEM's RealignToItem there, so False did not mean "no RealignToItem"); setting description updated (RealignToItem moves the stage Z, the script's own realignment only moves X/Y)
#               2026/09/30: fixed a crash at the first dewar refill / FEG flash: the Python module's ReportMinuteTime takes NO argument (assigning the value to a named persistent variable is a feature of the SerialEM script language, not of the Python wrapper), so the flash and refinement times are now stored with SetPersistentVar (helper storeMinuteTime); all sem.* calls of the scripts were audited against the module's command list afterwards
#               2026/09/28: FEG safety rules for the ZLP refinement (it is never run during dewar refills and never while/right after a FEG flash: new fegSettleTime setting, flash times tracked in the persistent variable PACEfegTime); the refinement is skipped with a warning when the energy filter slit is retracted (ReportEnergyFilter); checkColdFEG flashes on the interval itself and no longer calls LongOperation('FF', -1), which only stamped SerialEM's flash time without flashing
#               2026/09/28: added moveGroupZ (move the stage to the Z of the current target group before the fine Z correction, so every group starts at its own eucentric height); reworked the energy filter ZLP refinement: it now runs between target groups (at the end of a run) when slitInterval minutes and/or slitNGroup groups have passed, checks the dose rate of a Preview image at the tracking position (falling back to the Navigator item labeled slitNavLabel) and stops the acquisition if the refinement cannot be done; removed the old per-tilt refinement at a position outside the target pattern
#               2026/09/17: fixed fresh-run NameError on the first exposures (resumePN/resumePlus/resumeMinus/posResumed are now initialized before the first Tilt call); reverted the fineZ frame-saving toggle; fixed resetIS helper name collision; tilt-section trace logging
#               2026/09/17: added switchAli (re-anchor tracking target at the first branch switch with View and Preview references), tgtAlignTol (retry + skip for failed target centering at startTilt) and maxAlignError (abort data target branch / warn for tracking target when accumulated alignment error exceeds the limit at any tilt)
#               2026/09/16: replaced sem.Eucentricity(1) with fine eucentric Z refinement like Z_byV fineMag=1 (Record-area autofocus defocus); added IS reset loop after target realign
#               2026/08/27: v1.9.3 release
#               2026/05/13: added check for pixel sizes befor calling AlignBetweenMAgs
#               2026/03/22: added _0_0 suffix to central montage piece
#               2026/01/31: fixed tilt axis offset application in realignTo function 
#               2025/12/08: added Trial LD area for tracking TS as an option, added non-square option for target montage
#               2025/10/18: fixed crash when using both trackExpTime and zeroExpTime
#               2025/06/04: fixes after LD area Krios3 test
#               2025/04/30: added external sortByTilt
# ===================================================================

############ SETTINGS ############ 

startTilt       = 0         # starting tilt angle [degrees] (should be divisible by step)
minTilt         = -60       # minimum absolute tilt angle [degrees]
maxTilt         = 60        # maximum absolute tilt angle [degrees]
step            = 3         # tilt step [degrees]
groupSize       = 2         # group size for grouped dose-symmetric scheme (number of contiguously acquired images on one side of the tilt series)
freeStartTilt   = True      # take the first three exposures as startTilt, startTilt - step and startTilt + step before starting the grouped scheme, so the first branch switch happens at the smallest angles (2 * step) when both early branches still align to the startTilt reference (reduces the large off-target usually observed at the first branch switch)
minDefocus      = -3        # minimum defocus [microns] of target range (low defocus)
maxDefocus      = -5        # maximum defocus [microns] of target range (high defocus)
stepDefocus     = 0.5       # step [microns] between target defoci (between TS)

focusSlope      = 0.0       # [DEPRECATED] empirical linear focus correction [microns per degree] (obtained by linear regression of CTF fitted defoci over tilt series; microscope stage dependent)
delayIS         = 0.3       # delay [s] between applying image shift and Record
delayTilt       = 0.5         # delay [s] after stage tilt
zeroExpTime     = 0         # set to exposure time [s] used for start tilt image, if 0: use same exposure time for all tilt images
zeroDefocus     = 0         # set to defocus [microns] used for start tilt image, if 0: use same defocus for all tilt images

# Track settings
trackExpTime    = 0         # set to exposure time [s] used for tracking tilt series, if 0: use same exposure time for all tilt series
trackDefocus    = 0         # set to defocus [microns] used for tracking tilt series, if 0: use same defocus range for all tilt series
trackMag        = 0         # set to nominal magnification for tracking tilt series (make sure detector is still covered under the same beam conditions), if 0: use same mag for all tilt series
trackTwice      = True      # track in 2 steps, useful when large tracking shifts cause inaccuracies in alignment and hence, in residual errors for all targets, but causes double exposure of tracking area
trackUseTrial   = False     # Use Trial Low Dose Area for the tracking tilt series (not recommended unless you need to change the illuminated area)

# Geometry settings
pretilt         = 0         # pretilt [degrees] of sample in deg e.g. after FIB milling (if milling direction is not perpendicular to the tilt axis, estimate and add rotation)
rotation        = 0         # rotation [degrees] of lamella vs tilt axis in deg (should be 0 deg if lamella is oriented perpendicular to tilt axis)
measureGeo      = False     # estimates pretilt and rotation values of sample by measuring defocus on geo points saved in target setup or automatically determined points within tgt pattern

# Eucentricity settings
# Set the lamella eucentric height before taking the map the targets are added on.
# Before each tilt group, the script will refine the eucentric height at the tracking target (Record-area autofocus)
# and apply the residual Z offset to all targets in the group.
fineZ           = True      # fine residual Z correction at the tracking target; False = none, set the height beforehand
fineZTol        = 1         # convergence tolerance [um] of the fine Z correction
eucentricTargetDefocus = 0  # target defocus [um] of the fine Z correction (0 = eucentric focus)
moveGroupZ      = True      # move to the group's tracking Navigator item Z first (also with fineZ = False)

# Holey support settings
tgtPattern      = False     # use same tgt pattern on different stage positions (useful for collection on holey support film)
alignToP        = False     # use generic View image in buffer P to align to
refineVec       = False     # refine tgt pattern for local stage position by aligning furthest targets along each axis to to buffer P
refineGeo       = False     # uses on-the-fly CtfFind results of first image to refine geometry before tilting (only use when CTF fits on your sample seem reliable)

# Session settings
beamTiltComp    = True      # use beam tilt compensation (uses coma vs image shift calibrations)
addAF           = True      # does autofocus at the start of every tilt group, increases exposure on tracking TS drastically
previewAli      = True      # adds initial dose, but makes sure start tilt image is on target (uses view image and aligns to buffer P if alignToP == True)
viewAli         = True      # align to the View reference saved during target selection (works on its own, previewAli is not required)
switchAli       = True      # re-anchor the tracking target on the first image of BOTH branches (View + Preview at the switch tilt, plus a View at startTilt at the first branch switch); adds 2-3 images
trackInView     = False      # acquire the tracking target (target 1) in the View low dose area instead of Record, for its larger field of view; its autofocus still runs in Record at the same position (separate exposure)
viewPasses      = 2         # View alignment passes at every switchAli anchor; each pass after the first takes a new View image from the corrected position, so the second look sees what the first left over

# Output settings
sortByTilt      = True      # sorts tilt series by tilt angle after acquisition is completed (takes additional time), requires mrcfile module
binFinalStack   = 1         # bin factor for final saved stack after acquisition (unbinned stack will be deleted to save storage space)
delFinalStack   = False     # delete final tilt series stacks (only keeps frames for reconstruction to save storage space) 
doCtfFind       = True      # set to False to skip CTFfind estimation (only necessary if it causes crashes => if it does crash, SerialEM will output some troubleshoot data that you should send to David!) 
doCtfPlotter    = True      # runs ctfplotter instead of CTFfind, needs standalone version of 3dmod on PATH
extendedMdoc    = True      # saves additional info to .mdoc file

# Hardware settings
slowTilt        = True      # do backlash step for all tilt angles, on bad stages large tilt steps are less accurate
taOffsetPos     = 0         # additional tilt axis offset values [microns] applied to calculations for positive and...
taOffsetNeg     = 0         # ...negative branch of the tilt series (possibly useful for side-entry holder systems)
checkDewar      = True      # check if dewars are refilling before every acquisition
cryoARM         = True      # if you use a JEOL cryoARM TEM, this will keep the dewar refilling in sync
coldFEG         = True      # if you use a cold FEG, this will flash the gun whenever the dewars are being refilled
flashInterval   = 1         # hours between cold FEG flashes; 0 or -1: flash only during dewar refill (ignored on Krios, which uses FlashingAdvised)
fegSettleTime   = 3         # time [min] to wait after a FEG flash before refining the ZLP (emission is unstable right after it; 0 = no wait)
slitInterval    = 0         # minutes since the last ZLP refinement after which the slit is re-centered at the end of a target group (0 = no time criterion)
slitNGroup      = 1         # completed groups after which the slit is re-centered at the end of a group (0 = off); either this or slitInterval enables it
slitMinCounts   = 5         # min dose rate [unbinned counts/s] of a Preview image to refine the ZLP there; below it, try slitNavLabel, then stop (0 = no check)
slitNavLabel    = "ZLP"     # label (or note) of the Navigator item marking an empty/thin-ice position for the ZLP refinement, used when the target group is too thick

# Advanced settings
fitLimit        = 30        # refineGeo: minimum resolution [Angstroms] needed for CTF fit to be considered for refineGeo
parabolTh       = 9         # refineGeo: minimum number of passable CtfFind values to fit paraboloid instead of plane 
imageShiftLimit = 15        # maximum image shift [microns] SerialEM is allowed to apply (this is a SerialEM property entry, default is 15 microns)
dataPoints      = 4         # number of recent specimen shift data points used for estimation of eucentric offset (default: 4)
alignLimit      = 0.5       # maximum shift [microns] allowed for record tracking between tilts, should reduce loss of target in case of low contrast (not applied for tracking TS); also the threshold to take a second tracking image when using trackTwice
resetIS_AlignTo_Limit = 3   # max residual image shift [um] at the tracking target after realignment; if exceeded, reset the IS (stage move) and realign until below it
tgtAlignTries   = 5         # alignment attempts per target at startTilt; each one refines the previous result, and only falling below tgtAlignTol stops it early
tgtAlignTol     = 500       # max target centering error [nm] at startTilt during setup; met, it stops early, missed, it costs another attempt up to tgtAlignTries and only then skips the target (tracking target: warning only)
maxAlignError   = 500       # max accumulated alignment error [nm] during the tilt series; a data target's branch is aborted above it, the tracking target only warns
minCounts       = 0         # minimum mean counts per second of record image (if set > 0, tilt series branch will be aborted if mean counts are not sufficient)
ignoreNegStart  = False     # ignore first shift on 2nd branch, which is usually very large on bad stages
realignToItem   = False     # use SerialEM's RealignToItem instead of the script's own realignment (fresh run and resume); it also moves Z, the script's own only X/Y
autoStartTilt   = False     # Uses measured pretilt to set compensating startTilt      
tiltTargets     = 0         # Stage tilt at which targets were selected (if not 0, it will be automatically used as startTilt!)

# Target montage settings
tgtMontage      = False     # collect montage for each target using the shorter camera dimension (e.g. for square aperture montage tomography)
tgtMntSize      = [1, 1]    # size of montage pattern, has to be odd numbers (e.g.: [3, 3], [3, 5], [9, 7], ...)
tgtMntOverlap   = 0.05      # montage tile overlap as fraction of shorter camera dimension
tgtMntXOffset   = 0         # max offset [microns] applied along tilt axis throughout tilt series (+tgtMntXOffset is reached at maxTilt, -tgtMntXOffset at minTilt)
tgtMntFocusCor  = False     # do focus compensation for tiles of montage
tgtTrackMnt     = False     # set to True if you also want the tracking target to be a montage

debug           = False     # Enables additional output for a few processes (e.g. cross-correlation for all image alignments)
breakpoints     = False     # Waits at every debug output for user to press B key.

########## END SETTINGS ########## 

versionPACE = "1.10.5"

import serialem as sem
import os
import sys
import copy
import time
import struct
from datetime import datetime
import glob
from functools import wraps
import numpy as np
from scipy import optimize
if sortByTilt: 
    import subprocess
    import mrcfile
    from pathlib import Path

versionCheck = sem.IsVersionAtLeast("40200", "20240814")
if not versionCheck and sem.IsVariableDefined("warningVersion") == 0:
    runScript = sem.YesNoBox("\n".join(["WARNING: You are using a version of SerialEM that does not support all PACEtomo features. It is recommended to update to the latest SerialEM beta version!", "", "Do you want to run PACEtomo regardless?"]))
    if not runScript:
        sem.Exit()
    else:
        sem.SetPersistentVar("warningVersion", "")

# Runtime state (not settings, not written to the settings dump)
prevPn         = None       # tilt series branch (1 = plus, 2 = minus) of the previous tilt image
anchoredPns    = set()      # branches (1 = plus, 2 = minus) whose first image was already re-anchored to the saved references
logFileOpen    = False      # a log file is defined for this run, so SaveLog() saves without asking for a name

########### DESIGN CONTRACTS ###########
# Two rules that this script has violated before, each time with a quiet failure that looked like a physics
# problem. Read these before changing the alignment or the propagation code.

# 1. A correction that repairs a SHARED offset is propagated to everything that shares it, unconditionally.
#    Every image shift in this script is chained to the tracking target (target 1): the other targets are
#    placed relative to it at setup (ISX0 + their own SSX/SSY), and Tilt() adds the tracking target's measured
#    shifts to all of them at every tilt. So when a re-anchor corrects the tracking target, that correction
#    belongs to the whole group.
#    Withholding it does NOT leave the targets better placed - it leaves target 1 on its reference and every
#    other target off by exactly the withheld amount, i.e. at a DIFFERENT position. A poor but consistent
#    alignment is better: all targets equally off keeps the geometry, a split between target 1 and the rest
#    does not.
#    A suspicious correction is REPORTED, never dropped: log what it was and say which references to check.
#    The only legitimate restriction is the branch (pn), because each branch is anchored separately at
#    +step / -step and each anchor measures its own setpoint; shifting the other branch would overwrite a
#    value it measured independently. (Propagating to both branches happened to be harmless while there was a
#    SINGLE anchor and double-counts once there are two.)
#    This was violated by gating the switchAli propagation on the tracking target having a Preview reference
#    and on the match being within tgtAlignTol. Both gates look reasonable and together they made switchAli a
#    silent NO-OP in the default configuration (targetsFromMontage with onlyView writes only viewfile
#    entries): target 1 was re-centred and the rest were not.

# 2. alignTo() is a SAME-MAGNIFICATION command. Never route it to AlignBetweenMags.
#    Every call site compares images of the same low dose area - a View reference against a fresh View, a
#    Preview reference against a fresh Preview, or the hole reference in buffer P against a View binned and
#    cropped to match it. The two alignments that really cross magnifications (Preview to View) call
#    AlignBetweenMags directly in realignTo() and in the target setup loop.
#    SerialEM rejects AlignBetweenMags for same-mag/same-camera images ("the reference image must have a
#    larger field of view than the other in both dimensions"), so a pixel-size difference between two
#    same-mag images is NOT a magnification difference - it means the pixel size was reported wrongly for one
#    of them, which is exactly what the virtual references from PACEtomo_targetsFromMontage do. A
#    pixel-size-based routing therefore produced two script errors per aligned image and then fell back to the
#    AlignTo it should have called. (Upstream v1.9.3 had such a routing; removed.)

########### FUNCTIONS ###########

def checkFilling():
    global dewarFillTime
    filling = sem.AreDewarsFilling()
    timerStart = 0
    if filling >= 1:
        timerStart = time.time()
        log(datetime.now().strftime("%d.%m.%Y %H:%M:%S") + ": Dewars are filling...", color=4)
        if cryoARM:                                                                             # make sure both tanks are being filled on cryoARM
            sem.LongOperation("RS", "0", "RT", "0")
        if coldFEG:                                                                             # flash gun while dewars refill
            sem.LongOperation("FF", "0")
            reportFEGFlash()
    while filling >= 1:
        log("Dewars are still filling...")
        sem.Delay(60, "s")
        filling = sem.AreDewarsFilling()
    if timerStart > 0:
        log(f"Dewars finished filling after {(time.time() - timerStart) / 60} minutes.")
        dewarFillTime = time.time() - timerStart

def storeMinuteTime(name):                                                                      # store the current absolute time [min] in a persistent variable
    # NOTE: the Python module's ReportMinuteTime takes NO argument - assigning the value to a named
    # variable is a feature of the SerialEM script language, not of the Python wrapper.
    sem.SetPersistentVar(name, str(float(sem.ReportMinuteTime())))

def reportFEGFlash():                                                                           # record the time of a FEG flash (persistent, so it is also known in the following runs)
    storeMinuteTime("PACEfegTime")


def fegFlashDue():                                                                              # is a FEG flash due (flashInterval in hours; 0 or less: flash only during dewar refills)
    if flashInterval <= 0:
        return False
    if int(sem.IsVariableDefined("PACEfegTime")) == 0:
        return True                                                                             # no flash recorded yet
    return float(sem.ReportMinuteTime()) - float(sem.GetVariable("PACEfegTime")) >= flashInterval * 60

def waitForDewars():                                                                            # safety rule: no ZLP refinement while the dewars are refilling
    if int(sem.AreDewarsFilling()) < 1:
        return
    log("NOTE: The dewars are filling. Waiting for the refill to finish before the ZLP refinement...")
    if checkDewar:
        checkFilling()                                                                          # waits for the refill (and flashes the gun when a refill starts)
    else:
        while int(sem.AreDewarsFilling()) >= 1:
            log("Dewars are still filling...")
            sem.Delay(60, "s")

def waitForFEGSettle():                                                                         # safety rule: no ZLP refinement while or right after the FEG was flashed
    if not coldFEG or fegSettleTime <= 0:
        return
    if int(sem.IsVariableDefined("PACEfegTime")) == 0:
        log("DEBUG: No FEG flash has been recorded yet, not waiting for the gun to settle.")
        return
    since = float(sem.ReportMinuteTime()) - float(sem.GetVariable("PACEfegTime"))
    waited = 0
    while since < fegSettleTime and waited < fegSettleTime + 2:                                 # bounded loop: the reported time may only advance in whole minutes
        wait = int(min(300, np.ceil((fegSettleTime - since) * 60)))                             # wait in chunks of at most 5 min, so the log shows the progress
        log(f"NOTE: Waiting {wait} s for the FEG to settle after the last flash ({round(since, 1)} min ago, fegSettleTime = {fegSettleTime} min)...")
        sem.Delay(wait, "s")
        waited += wait / 60
        since = float(sem.ReportMinuteTime()) - float(sem.GetVariable("PACEfegTime"))
    if since < fegSettleTime:
        log(f"WARNING: Could not confirm that the FEG has settled after the last flash ({round(since, 1)} min ago, fegSettleTime = {fegSettleTime} min). Continuing with the ZLP refinement.")

def reportSlitState():                                                                          # slit width, energy loss, and whether the slit is inserted (None if not reported)
    try:
        slitWidth, energyLoss, slitIn, *_ = sem.ReportEnergyFilter()
        return float(slitWidth), float(energyLoss), int(slitIn)
    except Exception as e:
        log(f"DEBUG: Energy filter state could not be read ({e}).")
        return None, None, None

def checkColdFEG():
    """Flash the cold FEG at a target group boundary - never between the tilt series of one group.

    A flash is a blocking operation that changes the emission, so all tilt series of a target group should be
    taken under the same gun conditions. The call site is therefore the start of each run of the script, which
    is exactly one target group (one Acquire at Items pass), and never inside a tilt series.

    The interval ALONE decides, on every scope and in every run - there is no "unconditional" run type. One
    run of the script is one target group, and a run can be repeated for reasons that have nothing to do with
    time: a STOP and a new Acquire at Items after a setting was wrong, a re-collection of one group, a crash.
    Flashing each of those would wear the tip for no benefit, since only minutes have passed. So the rule is
    simply "has flashInterval passed since the last flash", and a restart minutes later does nothing.
    The one exception is the very first flash ever, when no time has been recorded yet: that one is done,
    because the emission's age is genuinely unknown then. After it PACEfegTime exists and the interval rules.

    Triggers:
      - Thermo/FEI (Krios): SerialEM's own FlashingAdvised decides. flashInterval is not used on those scopes -
        the gun knows better than a timer when it needs a flash, and a flash that is not advisable cannot be
        forced anyway (a high-temperature flash fails unless it is advisable).
      - JEOL (cryoARM): flashInterval hours since the last flash (persistent PACEfegTime). A value of 0 or below
        disables the interval; the gun is then only flashed when the dewars refill, which checkFilling() does
        whenever a refill starts.

    Returns True if a flash was done."""
    if not cryoARM:                                                                             # Routine for Krios CFEG with Advanced scripting >4
        flashLow = 0
        flashHigh = sem.IsFEGFlashingAdvised(1)
        if flashHigh == 1:
            sem.NextFEGFlashHighTemp(1)
        else:
            flashLow = sem.IsFEGFlashingAdvised(0)
        if flashLow == 1 or flashHigh == 1:
            log("NOTE: Flashing the cold FEG (advised by SerialEM).")
            sem.LongOperation("FF", "0")
            reportFEGFlash()
            return True
        log("NOTE: The gun is not flashed at the start of this group: SerialEM does not advise a flash. (There is no interval on a Krios.)")
        return False
    if int(sem.IsVariableDefined("PACEfegTime")) == 0:
        log("NOTE: Flashing the cold FEG: no previous flash is on record, so the age of the emission is unknown. From now on flashInterval decides.")
    elif fegFlashDue():
        log(f"NOTE: Flashing the cold FEG ({flashInterval} h since the last flash).")
    else:
        since = (float(sem.ReportMinuteTime()) - float(sem.GetVariable("PACEfegTime"))) / 60
        log(f"DEBUG: No FEG flash: {round(since, 2)} h since the last one, flashInterval is {flashInterval} h.")
        return False
    sem.LongOperation("FF", "0")
    reportFEGFlash()
    return True

def abortSlitZLP(message):                                                                      # stop the acquisition if the ZLP refinement cannot be done
    log("ERROR: " + message)
    navAcq = sem.ReportIfNavAcquiring()
    if (int(navAcq[0]) if isinstance(navAcq, (tuple, list)) else int(navAcq)) == 1:
        log("NOTE: Stopping the Navigator acquisition so that no data is collected with a mis-aligned energy filter.")
        sem.EndAcquireAtItems(1)
    sem.OKBox(message + "\n\nThe acquisition was stopped. Please check the energy filter, the beam and the ZLP position in the Navigator before restarting!")
    saveLog()
    sem.Exit()

def runZLPRefinement():                                                                         # run RefineZLP, abort if it fails
    error = None
    sem.NoMessageBoxOnError(1)
    try:
        sem.RefineZLP()
    except Exception as e:
        error = e
    finally:
        sem.NoMessageBoxOnError(0)
    if error is not None:
        abortSlitZLP(f"The energy filter ZLP refinement failed ({error})!")

def findSlitNavItem():                                                                          # index of the Navigator item that marks a position for the ZLP refinement
    zlpID = int(sem.NavIndexWithLabel(slitNavLabel))
    if zlpID == 0:
        zlpID = int(sem.NavIndexWithNote(slitNavLabel))
    return zlpID

def measureSlitDose(where):                                                                     # dose rate of a Preview image at the current position [unbinned counts/s]
    sem.SetImageShift(0, 0)
    sem.L()
    counts = float(sem.ReportMeanCounts("A", 1))
    log(f"ZLP dose check at {where}: {round(counts, 2)} counts/s (minimum: {slitMinCounts} counts/s; a low value means that too much material is in the beam)")
    return counts

def checkSlitZLP():
    """Refine the energy filter ZLP at the end of a target group, before the next group starts.

    Runs when slitInterval (minutes) and/or slitNGroup (groups) have passed since the last
    refinement; both counters are persistent, so they work across the runs of a group series. The
    stage is tilted to startTilt and the dose rate of a Preview image is checked at the tracking
    position: the ZLP is best centered where the beam passes through little material, which also
    gives the highest count rate. Below slitMinCounts the stage moves to the item labeled
    slitNavLabel; if the dose is insufficient there as well, or RefineZLP fails, the Navigator
    acquisition is stopped rather than collecting data with a mis-aligned filter.

    Safety: never during a dewar refill (waited out) or while/right after a FEG flash
    (fegSettleTime after PACEfegTime). A retracted slit skips the refinement with a warning."""

    if slitInterval <= 0 and slitNGroup <= 0:
        return

    now = float(sem.ReportMinuteTime())
    if int(sem.IsVariableDefined("PACEslitTime")) == 1 and int(sem.IsVariableDefined("PACEslitGroups")) == 1:
        elapsed = now - float(sem.GetVariable("PACEslitTime"))
        groups = float(sem.GetVariable("PACEslitGroups")) + 1                                   # the group that was just completed is counted
        initialized = True
    else:
        elapsed = None
        groups = 1
        initialized = False

    if not ((slitInterval > 0 and elapsed is not None and elapsed >= slitInterval) or
            (slitNGroup > 0 and groups >= slitNGroup)):
        if not initialized:                                                                     # first run with these criteria: only start the time reference
            storeMinuteTime("PACEslitTime")
            log("NOTE: Energy filter ZLP refinement counters were initialized (no previous refinement found).")
        sem.SetPersistentVar("PACEslitGroups", str(int(groups)))
        log(f"DEBUG: Energy filter ZLP refinement is not due yet ({int(groups)} group(s) acquired, {round(elapsed, 1) if elapsed is not None else 'no'} min since the last refinement).")
        return

    log(f"Refining the energy filter ZLP ({int(groups)} group(s) acquired, {round(elapsed, 1) if elapsed is not None else 'no'} min since the last refinement)...", style=1)
    waitForDewars()                                                                             # safety rule: no ZLP refinement while the dewars are refilling...
    waitForFEGSettle()                                                                          # ...or while the FEG is flashing / has just flashed
    slitWidth, energyLoss, slitIn = reportSlitState()                                           # ...and only with the slit inserted
    if slitIn == 0:
        log("WARNING: The energy filter slit is retracted. Skipping the ZLP refinement, since there is nothing to center (the refinement is attempted again at the next group).")
        return
    if slitIn is not None:
        log(f"Energy filter: slit {slitWidth} eV, energy loss {energyLoss} eV, slit inserted.")
    sem.GoToLowDoseArea("R")                                                                    # the stage is still at the tracking position of this group
    sem.TiltTo(startTilt)                                                                       # refine the ZLP at the anchor tilt of the tilt series
    zlpID = 0
    stagePos = None
    if slitMinCounts > 0:
        if measureSlitDose("the target group") < slitMinCounts:
            zlpID = findSlitNavItem()
            if zlpID == 0:
                abortSlitZLP(f"The dose rate is too low for the ZLP refinement and no Navigator item labeled [{slitNavLabel}] was found!")
            stagePos = sem.ReportStageXYZ()                                                     # stage position of the target group, to return to it afterwards
            log(f"NOTE: Moving to the ZLP position (Navigator item [{zlpID}]) for the energy filter refinement...")
            sem.MoveToNavItem(zlpID)
            if measureSlitDose(f"the ZLP position [{zlpID}]") < slitMinCounts:
                abortSlitZLP(f"The dose rate is too low for the ZLP refinement, both at the target group and at the ZLP position [{zlpID}]!")
    waitForDewars()                                                                             # in case a refill started during the dose check
    waitForFEGSettle()
    runZLPRefinement()
    if zlpID != 0:
        sem.MoveStageTo(*stagePos)
        log("NOTE: Moved back to the tracking position of the target group.")
    storeMinuteTime("PACEslitTime")                                                             # store the time of this refinement for the following runs
    sem.SetPersistentVar("PACEslitGroups", "0")
    log("NOTE: Energy filter ZLP refinement done.")

def checkValves():
    if not int(sem.ReportColumnOrGunValve()):
        sem.SetColumnOrGunValve(1)

def retryOpen(max_attempts=5, delay=5):
    """Decorator to retry function on permission exception."""

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            attempts = 0
            while attempts < max_attempts:
                try:
                    return func(*args, **kwargs)
                except (PermissionError, sem.SEMerror) as e:
                    attempts += 1
                    if attempts == max_attempts:
                        raise e
                    log(f"WARNING: File [{args[0]}] could not be opened. Trying again... [{attempts}]")
                    time.sleep(delay)
            return None
        return wrapper
    return decorator

def openOldFile(file_path, max_attempts=5, delay=5):
    # Allow for multiple attempts to open file to prevent crash when file is being copied during access
    attempts = 0
    while attempts < max_attempts:
        try:
            sem.NoMessageBoxOnError(1)
            sem.OpenOldFile(file_path)
            # Break on success
            break
        except Exception as e:
            attempts += 1
            if attempts == max_attempts:
                raise e
            log(f"WARNING: File [{file_path}] could not be opened. Trying again... [{attempts}]")
            time.sleep(delay)
        finally:
            sem.NoMessageBoxOnError(0)

@retryOpen()
def parseTargets(file_path):
    """Reads targets file."""

    with open(file_path) as f:                                                                         # open last tgts or tgts_run file
        targetFile = f.readlines()

    targets = []
    geoPoints = []
    savedRun = []
    branch = None
    resume = {"sec": 0, "pos": 0}
    for line in targetFile:
        col = line.strip(os.linesep).split(" ")
        if col[0] == "": continue
        if line.startswith("_set") and len(col) == 4:
            if col[1] in globals():
                log(f"WARNING: Read setting from tgts file and overwrite: {col[1]} = {col[3]}")
                globals()[col[1]] = float(col[3])
            else:
                log(f"WARNING: Attempted to overwrite {col[1]} but variable does not exist!")
        elif line.startswith("_bset") and len(col) == 4:
            if col[1] in globals():
                val = True if col[3].lower() in ["true", "yes", "y", "on"] else False
                log(f"WARNING: Read setting from tgts file and overwrite: {col[1]} = {val}")
                globals()[col[1]] = val
            else:
                log(f"WARNING: Attempted to overwrite {col[1]} but variable does not exist!")                
        elif line.startswith("_spos"):
            resume["sec"] = int(col[2].split(",")[0])
            resume["pos"] = int(col[2].split(",")[1])
        elif line.startswith("_tgt"):
            targets.append({})
            branch = None
        elif line.startswith("_pbr"):
            savedRun.append([{},{}])
            branch = 0
        elif line.startswith("_nbr"):
            branch = 1
        elif line.startswith("_geo"):
            geoPoints.append({})
            branch = "geo"
        else:
            if branch is None:
                targets[-1][col[0]] = col[2]
            elif branch == "geo":
                geoPoints[-1][col[0]] = float(col[2])
            else:
                savedRun[-1][branch][col[0]] = col[2]
    if savedRun == []: savedRun = False
    return targets, savedRun, resume, geoPoints

@retryOpen()
def updateTargets(fileName, targets, position=[], sec=0, pos=0):
    output = ""
    if sec > 0 or pos > 0:
        output += "_set startTilt = " + str(startTilt) + "\n"
        output += "_set minTilt = " + str(minTilt) + "\n"
        output += "_set maxTilt = " + str(maxTilt) + "\n"
        output += "_set step = " + str(step) + "\n"
        output += "_set pretilt = " + str(pretilt) + "\n"
        output += "_set rotation = " + str(rotation) + "\n"
        output += "_spos = " + str(sec) + "," + str(pos) + "\n" * 2
    for pos in range(len(targets)):
        output += "_tgt = " + str(pos + 1).zfill(3) + "\n"
        for key in targets[pos].keys():
            output += key + " = " + targets[pos][key] + "\n"
        if position != []:
            output += "_pbr" + "\n"
            for key in position[pos][1].keys():
                output += key + " = " + str(position[pos][1][key]).strip("[]").replace("np.float64(", "").replace(")", "").replace(" ","") + "\n"   # temp fix for numpy>=2.0 changing str output for list of numbers to include np.float64()
            output += "_nbr" + "\n"
            for key in position[pos][2].keys():
                output += key + " = " + str(position[pos][2][key]).strip("[]").replace("np.float64(", "").replace(")", "").replace(" ","") + "\n"   # temp fix for numpy>=2.0 changing str output for list of numbers to include np.float64()     
        output += "\n"
    with open(fileName, "w") as f:
        f.write(output)

@retryOpen()
def writeAutodoc():
    sem.WriteAutodoc()

def geoPlane(x, a, b):
    return a * x[0] + b * x[1]

def geoPara(x, a, b, c, d, e):
    return a * x[0] + b * x[1] + c * (x[0]**2) + d * (x[1]**2) + e * x[0] * x[1]

def parseMdoc(mdocFile):
    with open(mdocFile, "r") as f:
        content = f.readlines()
    header = []
    items = []
    newItem = {}
    index = 0

    for line in content:
        col = line.strip().split()
        if len(col) == 0: 
            if "ZValue" in newItem.keys():
                items.append(newItem)
                newItem = {}
                continue
            else:
                continue
        if line.startswith("[ZValue"):
            index += 1
            newItem = {"index": index, "ZValue": col[2].strip("]")}
        elif "ZValue" in newItem.keys():
            newItem[col[0]] = [val for val in col[2:]]
        else:
            header.append(line.strip())
    if "ZValue" in newItem.keys(): # append last item
        items.append(newItem)
    return header, items

def writeMdoc(header, items, filename):
    content = ""
    for line in header:
        if line.startswith("[T"):
            content += os.linesep
        content += line + os.linesep
    content += os.linesep
    for i, item in enumerate(items):
        content += "[ZValue = " + str(i) + "]" + os.linesep
        item.pop("ZValue")
        item.pop("index")
        for key, attr in item.items():
            content += key + " = " + (" ".join(attr) if key != "DateTime" else "  ".join(attr)) # Date and time is separated by double space in SerialEM
            content += os.linesep
        if i < len(items) - 1: # Don't add additional linebreak at end of file
            content += os.linesep
    with open(filename, "w", newline="") as f:
        f.write(content)
    return

def getExtendedHeader(filename):
    with open(filename, "rb") as mrc_file:
        mrc = mrc_file.read(4096)

    # MRC header format SERI (SERI is not covered by mrcfile)
    format = ""
    for char in struct.iter_unpack("s", mrc[104:108]):
        format += char[0].decode("utf-8")
    log(f"DEBUG: MRC format: {format}")

    if format == "SERI":
        # Get number of sections
        section_number = struct.unpack("i", mrc[8: 12])[0]
        log(f"DEBUG: Number of sections: {section_number}")

        # Get bytes per section
        bytes_per_section = struct.unpack("h", mrc[128: 130])[0]
        log(f"DEBUG: Bytes per section: {bytes_per_section}")

        # Bitflags
        bitflags = struct.unpack("h", mrc[130: 132])[0]
        log(f"DEBUG: Bitflags: {bitflags}")
        """
        https://bio3d.colorado.edu/imod/doc/mrc_format.txt
        1 = Tilt angle in degrees * 100  (2 bytes)
        2 = X, Y, Z piece coordinates for montage (6 bytes)
        4 = X, Y stage position in microns * 25   (4 bytes)
        8 = Magnification / 100 (2 bytes)
        16 = Intensity * 25000  (2 bytes)
        32 = Exposure dose in e-/A2, a float in 4 bytes
        128, 512: Reserved for 4-byte items
        64, 256, 1024: Reserved for 2-byte items
        If the number of bytes implied by these flags does
        not add up to the value in nint, then nint and nreal
        are interpreted as ints and reals per section
        """

        section_data = []
        for i in range(1024, 1024 + bytes_per_section * section_number, bytes_per_section):     # extended header starts at byte 1024
            section_data.append(mrc[i:i + bytes_per_section])

        return section_data
    
    return None

def writeExtendedHeader(filename, section_data):
    with open(filename, "r+b") as mrc_file:
        mrc_file.seek(1024)
        mrc_file.write(b"".join(section_data))

@retryOpen()
def sortTS(ts_name):
    # Check for SPACEtomo installation to run sorting in background
    try:
        import SPACEtomo
        import inspect
        cli = Path(inspect.getfile(SPACEtomo)).parent / "CLI.py"
        SPACEtomo_version = SPACEtomo.__version__
    except ImportError:
        SPACEtomo_version = "0.0.0"
    
    from packaging.version import Version
    if Version(SPACEtomo_version) >= Version("1.3.1b19"):
        log(f"Sorting {ts_name} by tilt angle in background using SPACEtomo...")
        DETACHED_PROCESS = 0x00000008 # From here: https://stackoverflow.com/questions/89228/calling-an-external-command-in-python#2251026
        try:
            subprocess.Popen([sys.executable, cli, "sort", str(Path(curDir) / f"{ts_name}")], creationflags=DETACHED_PROCESS)
        except ValueError:      # Creationflags only supported on Windows
            subprocess.Popen([sys.executable, cli, "sort", str(Path(curDir) / f"{ts_name}")])
        return
    log(f"NOTE: Consider installing or updating SPACEtomo to sort tilt series in background!")

    log(f"Sorting {ts_name} by tilt angle...")
    if os.path.exists(os.path.join(curDir, ts_name + ".mdoc")):
        # Read mdoc file
        header, tilts = parseMdoc(os.path.join(curDir, ts_name + ".mdoc"))
        # Make list of tilt angles
        tiltAngles = [float(tilt["TiltAngle"][0]) for tilt in tilts]
        log(f"DEBUG: Tilts before sorting: {tiltAngles}")
        # Get extended header data
        ext_header_sections = getExtendedHeader(os.path.join(curDir, ts_name))
        log(f"DEBUG: MRC header sections: {len(ext_header_sections)}")
        # Open mrc file
        with mrcfile.open(os.path.join(curDir, ts_name), "r+") as mrc:
            stack = mrc.data
            log(f"DEBUG: MRC data dims: {np.array(stack).shape}")
            # Sort tilts and stack according to tilt angle
            zippedTilts = sorted(zip(tiltAngles, tilts, stack, ext_header_sections), key=lambda x: x[0])
            tiltAngles, tilts, stack, ext_header_sections = zip(*zippedTilts)
            log(f"DEBUG: Tilts after sorting: {tiltAngles}")
            stack = np.array(stack)
            # Save new stack in same file
            mrc.set_data(stack)
        # Update extended header
        writeExtendedHeader(os.path.join(curDir, ts_name), ext_header_sections)
        # Rename original mdoc
        os.rename(os.path.join(curDir, ts_name + ".mdoc"), os.path.join(curDir, os.path.splitext(ts_name)[0] + "_unsorted.mrc.mdoc"))
        # Save sorted mdoc
        writeMdoc(header, tilts, os.path.join(curDir, ts_name + ".mdoc"))
        log(f"NOTE: {ts_name} was sorted by tilt angle!")
    else:
        log(f"WARNING: {ts_name}.mdoc file could not be found! Tilt series stack was not sorted!")

def bin2d(img, factor):
    # Add third dimension if img is not stack
    if img.ndim == 2:
        img = np.expand_dims(img, 0)
    # Only bin in 2D and keep stack size
    factors = (1, factor, factor)
    # Calculate the new dimensions after cropping to allow even binning
    new_shape = tuple((dim // factor) * factor for dim, factor in zip(img.shape, factors))
    # Center crop the array to the new dimensions
    slices = tuple(slice((dim - new_dim) // 2, (dim + new_dim) // 2) for dim, new_dim in zip(img.shape, new_shape))
    cropped_img = img[slices]
    # Determine the new shape for reshaping
    reshaped_shape = np.array([(dim // factor, factor) for dim, factor in zip(cropped_img.shape, factors)]).reshape(-1)
    # Reshape the array
    reshaped_img = cropped_img.reshape(reshaped_shape)
    # Calculate the mean along the new axes
    for i in range(-1, -cropped_img.ndim-1, -1):
        reshaped_img = reshaped_img.mean(axis=i)
    # Remove added dimension
    if reshaped_img.shape[0] == 1:
        reshaped_img = reshaped_img[0, :, :]
    return reshaped_img

@retryOpen()
def binStack(ts_name, factor):
    factor = int(factor)
    log(f"Binning {ts_name} by {factor}...")
    if checkFrames(ts_name):
        # Check if tilt stack file exists
        if os.path.exists(os.path.join(curDir, ts_name)):
            # Open mrc file
            with mrcfile.open(os.path.join(curDir, ts_name), "r+") as mrc:
                stack = mrc.data
                voxel_size = mrc.voxel_size.x
                # Bin stack by factor
                stack = bin2d(stack, factor)
                # Save new stack in same file
                mrc.set_data(stack.astype(np.int16))
                # Update header pixel size
                mrc.voxel_size = voxel_size * factor
            log(f"NOTE: {ts_name} was binned by {factor}. Please use saved frames to regenerate the unbinned tilt series.")
        else:
            log(f"WARNING: {ts_name} file could not be found!")

def checkFrames(ts_name):
    # Check if frame saving is available by checking if warning was accepted by user at start of script
    if sem.IsVariableDefined("warningFramePath") == 0:
        # Make sure frames were saved
        try:
            frame_file, frame_dir, frame_name = sem.ReportLastFrameFile()
            if len(glob.glob(os.path.join(frame_dir, os.path.splitext(ts_name)[0] + "*"))) > 0:
                return True
        except sem.SEMerror:
            log(f"DEBUG: No last frame file found. Assuming no frames were saved.")

    log(f"WARNING: Frames for {ts_name} could not be found. Keeping tilt stack unprocessed.")
    return False

def alignTo(buffer, debug=False):
    # Plain same-magnification correlation - see DESIGN CONTRACT 2 at the top of this file. Do not route this to
    # AlignBetweenMags: every call site compares images of the SAME low dose area, and SerialEM rejects that
    # command for same-mag/same-camera images.
    sem.AlignTo(buffer, 0, 0, 0, int(debug))
    if debug:
        try:
            sem.AddBufToStackWindow("A", 0, 0, 0, 0, "CC") #M #S [#B] [#O] [title]
        except AttributeError:
            # Show CC briefly, then switch back to aligned buffer for buffer shift
            sem.Delay(1, "s")
        sem.Copy("B", "A")
        sem.AlignTo(buffer)

def alignViewTwice(reference, label, tol=None, tries=None):
    """Align a fresh View image to the saved reference `reference` and refine it with more View images.

    The first AlignTo moves the image shift, so the image it measured is now stale: whatever error is left is
    only visible in a NEW image taken from the corrected position. Each extra pass therefore takes a new View
    image and aligns it again. Returns the residual [nm] of the last pass and logs every pass.

    This is the "twice" the tracking target gets at a branch switch: the first pass gets the target into the
    field, the second measures what the first left over. Re-aligning the SAME image a second time would impose
    the same correction again and double it, which is why the extra pass is a new exposure, not a new AlignTo.
    """
    # Looked up at call time, not bound as defaults: the targets file can override these through parseTargets.
    if tol is None:
        tol = tgtAlignTol
    if tries is None:
        tries = viewPasses
    err = np.inf
    for viewPass in range(max(1, int(tries))):
        sem.ReadOtherFile(0, "O", reference)                                                    # re-read it every pass: the alignment below does not modify O, but this keeps the reference independent of buffer state
        sem.V()
        alignTo("O", debug)
        ASX, ASY = sem.ReportAlignShift()[4:6]
        err = float(np.hypot(ASX, ASY))
        log(f"Switch alignment ({label}, pass {viewPass + 1} of {max(1, int(tries))}) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")
        if err <= tol:
            break
        if viewPass + 1 < max(1, int(tries)):
            log(f"NOTE: {label} is {round(err)} nm from the reference, above the {tol} nm tolerance. Taking another View image from the corrected position and aligning again.")
    return err

def realignTo(nav_id=None, target=None):
    if target is not None and not realignToItem:
        # Move stage to target position
        tilt_axis_offset = [float(offset) for offset in sem.ReportTiltAxisOffset()[1:3]]
        sem.MoveStageTo(float(target["stageX"]) + tilt_axis_offset[0], float(target["stageY"]) + tilt_axis_offset[1])
        if "viewfile" in target.keys():
            sem.ReadOtherFile(0, "O", target["viewfile"]) # reads view file for first AlignTo instead
            sem.V()
            alignTo("O", debug)
            ASX, ASY = sem.ReportAlignShift()[4:6]
            log(f"Alignment (View) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")    
        # A View tracking series is aligned to its own View reference only: running the Preview (Record mag)
        # reference against it would be a cross-magnification match against an image of a different area, which
        # is exactly the unreliable step this mode exists to avoid. The View alignment above is the anchor.
        if "tgtfile" in target.keys() and not (trackInView and target.get("LDArea") == "V"):
            sem.ReadOtherFile(0, "O", target["tgtfile"]) # reads tgt file for first AlignTo instead
            sem.L()
            alignTo("O", debug)
            _, _, ASX, ASY = sem.ReportAlignShift()[2:6]
            log(f"Alignment (Prev) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")
        elif "viewfile" in target.keys() and previewAli and not (trackInView and target.get("LDArea") == "V"):
            # Use align between mags to align preview image to view image
            # If View image was already aligned, take new centered View image at startTilt and use as reference instead
            sem.V()
            sem.Copy("A", "O")
            # Check defocus offset
            sem.GoToLowDoseArea("R") # Switch to R before applying defocus offset to not mess with potential mP/nP offsets between View and Rec
            defocus_offset = max(-10, sem.ReportLDDefocusOffset("V"))
            if defocus_offset != 0:
                sem.ChangeFocus(defocus_offset) # Higher defocus for better correlation, but max at 10 to avoid major distortions
            sem.L()
            try:
                sem.NoMessageBoxOnError(1)
                sem.AlignBetweenMags("O", -1, -1, -1)
            except sem.SEMerror as e:
                log(f"WARNING: AlignBetweenMags (Preview to View) failed ({e}). Falling back to AlignTo.")
                sem.AlignTo("O")
            finally:
                sem.NoMessageBoxOnError(0)
            _, _, ASX, ASY = sem.ReportAlignShift()[2:6]
            if defocus_offset != 0:
                sem.ChangeFocus(-defocus_offset) # Reset focus
            log(f"Alignment (Pv2V) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")
        else:
            if "viewfile" not in target.keys():
                log(f"WARNING: No target file or view file found for realignment!")
            elif not previewAli:
                log("NOTE: Preview alignment is off (previewAli = False), so the tracking target is left aligned to its saved View reference only.")
    elif nav_id is not None:
        sem.RealignToOtherItem(nav_id, 1)
    else:
        log(f"WARNING: No target provided for realignment!")

def resetISAlignToLimit(target):
    """Reduce the residual image shift at the tracking target to below resetIS_AlignTo_Limit, so the
    IS of the other targets in the group stays within imageShiftLimit. ResetImageShift moves the
    stage, then the target is realigned with View and the IS re-checked. If the limit cannot be
    reached, the IS needed for alignment is kept and the acquisition continues.
    (Named without underscores to not shadow the resetIS_AlignTo_Limit setting.)"""

    # ReportImageShift is adjusted for the low dose area shift, so the limit has to be checked in the area the
    # tracking target is actually acquired in - otherwise the number compared against resetIS_AlignTo_Limit is
    # offset by the difference between the two areas' shifts.
    trackLDArea = targets[0].get("LDArea", "R") if trackInView else "R"
    sem.GoToLowDoseArea(trackLDArea)
    for isIter in range(10):
        ISX, ISY, *_ = sem.ReportImageShift()
        if abs(ISX) < resetIS_AlignTo_Limit and abs(ISY) < resetIS_AlignTo_Limit:
            break
        log(f"Resetting image shift: {round(ISX, 2)}, {round(ISY, 2)} um exceeds limit ({resetIS_AlignTo_Limit} um). Moving stage to compensate and realigning...")
        sem.ResetImageShift()
        if "viewfile" in target.keys():
            sem.ReadOtherFile(0, "O", target["viewfile"])
            sem.V()
            alignTo("O", debug)
            ASX, ASY = sem.ReportAlignShift()[4:6]
            log(f"Alignment (View) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")
        else:
            log("WARNING: No view file for tracking target. Cannot realign after ResetImageShift!")
            break
        sem.GoToLowDoseArea(trackLDArea)
    else:
        log(f"WARNING: Image shift still exceeds the limit ({resetIS_AlignTo_Limit} um) after {isIter + 1} attempts. Keeping the IS needed for alignment and continuing with the acquisition.")

def disable_frame_saving(area="R"):
    """Turn off frame saving for a low dose area while autofocus runs in it, so the focus images leave no frame
    files behind. Autofocus images exist only to measure the defocus; saving them just fills the frame folder and
    costs write time per exposure.

    SetDoseFracParams takes #D (dose fractionation) before #S (frame saving), and #D cannot be read back, so
    dose fractionation is switched off as well - the autofocus images are not saved either way. Restore the set
    with RestoreCameraSet(area) afterwards. Returns True if the change was applied, so callers can decide whether
    a restore is needed."""
    try:
        sem.SetDoseFracParams(area, 0, 0)
        return True
    except Exception as e:
        log(f"WARNING: Could not disable frame saving for the {area} area during autofocus ({e}). Frames may be saved for the autofocus images.")
        return False

# Kept for the fine Z call site and any targets file that refers to the old name.
disable_record_frame_saving = disable_frame_saving

def reanchorTracking(switchTilt, pn, verifyAtStart=True):
    """Re-anchor the tracking target to the references saved when the target was added, on the first image of
    each tilt series branch, while the tilt is still one step away from the start tilt.

    With verifyAtStart the anchor is re-established at the startTilt first (tilt back, align a View image to the
    View reference) before the tilt goes to the switch tilt - that is the first branch switch, where the stage
    arrives from the far end of the other branch and the startTilt reference is worth re-establishing after the
    large swing. Without it, the setpoint of this branch was just established (the plus branch's first image
    follows the start tilt image directly), so only the alignment at the switch tilt is needed.

    At the switch tilt the Preview (target) reference is aligned as the FIXED anchor, while the View reference
    serves as an independent quality check: both residuals are reported and compared against tgtAlignTol, and a
    disagreement between the two references is flagged instead of silently choosing one. The resulting image
    shift is stored in the tracking target's setpoint so that the re-anchoring is applied to this image and all
    following images of the branch."""
    target = targets[0]
    if "viewfile" not in target.keys() and "tgtfile" not in target.keys():
        log(f"WARNING: switchAli: no View or target reference saved for the tracking target, cannot re-anchor at {switchTilt} deg!")
        return
    log(f"Re-anchoring tracking target at {switchTilt} deg ({'positive' if pn == 1 else 'negative'} branch)...", style=1)
    if verifyAtStart:
        sem.TiltTo(startTilt)                                                                   # small move back to the start tilt
    sem.SetImageShift(position[0][pn]["ISXset"], position[0][pn]["ISYset"])                     # start from the tracking setpoint of this branch, not the IS left over from the last data target
    baseISX, baseISY, *_ = sem.ReportImageShift()                                               # baseline for the correction: what the alignments below actually add
    if verifyAtStart and "viewfile" in target.keys():
        startErr = alignViewTwice(target["viewfile"], f"View at {startTilt} deg")
        if startErr > tgtAlignTol:
            log(f"WARNING: Tracking target could not be verified at the start tilt ({round(startErr)} nm > {tgtAlignTol} nm tolerance).")
    sem.TiltTo(switchTilt)                                                                      # tilt to the switch tilt
    sem.Delay(delayTilt, "s")                                                                   # let the stage settle before the images below are taken
    # Independent quality check: View reference
    viewErr = np.inf
    if "viewfile" in target.keys():
        viewErr = alignViewTwice(target["viewfile"], f"View at {switchTilt} deg")
    # Fixed anchor: Preview (target) reference, aligned last so the final image shift is anchored to it.
    # With a View tracking series there is no Preview image to anchor to - the Preview reference is a Record-mag
    # image of a different area - so the View reference from above is the anchor, and the two-reference
    # agreement check below does not apply.
    prevErr = np.inf
    trackIsView = trackInView and target.get("LDArea") == "V"
    if "tgtfile" in target.keys() and not trackIsView:
        sem.ReadOtherFile(0, "O", target["tgtfile"])                                            # reads tgt file for first AlignTo instead
        sem.L()
        alignTo("O", debug)
        ASX, ASY = sem.ReportAlignShift()[4:6]
        prevErr = np.hypot(ASX, ASY)
        log(f"Switch alignment (Prev at {switchTilt} deg) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")
    else:
        if trackIsView:
            log("NOTE: switchAli: the tracking target is a View series (trackInView), so its saved View reference is the anchor and no Preview reference is used.")
        else:
            log("NOTE: switchAli: no Preview (target) reference saved for the tracking target, using the View reference as the anchor.")
    # Use the two references as independent checks, report agreement/disagreement instead of choosing
    if viewErr < np.inf and prevErr < np.inf:
        if viewErr <= tgtAlignTol and prevErr <= tgtAlignTol:
            log(f"NOTE: Switch references agree (View {round(viewErr)} nm, Preview {round(prevErr)} nm, both within the {tgtAlignTol} nm tolerance).")
        else:
            log(f"NOTE: Switch references disagree: View error {round(viewErr)} nm vs Preview error {round(prevErr)} nm (tolerance {tgtAlignTol} nm). The Preview reference is the fixed anchor.")
    if "tgtfile" in target.keys() and not trackIsView and prevErr > tgtAlignTol and viewErr <= tgtAlignTol:   # anchor failed but the View is acceptable: explicit fallback
        log("NOTE: Preview reference exceeded the tolerance while the View reference is acceptable, re-anchoring with the View reference instead.")
        prevErr = alignViewTwice(target["viewfile"], f"View at {switchTilt} deg, re-aligned")
    anchorErr = prevErr if ("tgtfile" in target.keys() and not trackIsView) else viewErr
    if anchorErr > tgtAlignTol:
        log(f"WARNING: The reference match for the tracking target is {round(anchorErr)} nm at {switchTilt} deg ({tgtAlignTol} nm tolerance). The correction is still propagated so that all targets stay together, but check the reference images - a poor match usually means a bad View or Preview reference.")
    # The tracking target takes the freshly measured IS, so its own switch image starts from the re-anchored
    # position instead of the setpoint it was predicted from.
    position[0][pn]["ISXset"], position[0][pn]["ISYset"], *_ = sem.ReportImageShift()

    # Correction that the re-alignment actually applied: the difference between the setpoint the alignment
    # started from and the image shift it converged to, measured in the same context. It does NOT contain the
    # tilt-induced specimen movement, because that is handled per target by calcSSChange in Tilt(); a value taken
    # across the tilt would apply it twice.
    dISX = position[0][pn]["ISXset"] - baseISX
    dISY = position[0][pn]["ISYset"] - baseISY

    # Propagate to every target OF THIS BRANCH, unconditionally - see DESIGN CONTRACT 1 at the top of this file.
    # The offset belongs to the whole group because every target's image shift is chained to the tracking
    # target's; keeping it in the tracking target alone would leave all the others off by exactly this amount.
    # Only pn is shifted: each branch is anchored separately and each anchor measures its own setpoint, so
    # shifting the other branch too would overwrite a value it measured independently.
    # A poor match or a suspiciously large value is reported, never withheld - withholding would split the
    # tracking target from the data targets, which is worse than a poor but consistent placement.
    if abs(dISX) > 0 or abs(dISY) > 0:
        if float(np.hypot(dISX, dISY)) > imageShiftLimit:
            log(f"WARNING: The re-anchor correction is {round(float(np.hypot(dISX, dISY)), 2)} um, more than imageShiftLimit ({imageShiftLimit} um). It is propagated anyway, but check the reference images of the tracking target - a correction this large usually means a bad match.")
        for i in range(1, len(position)):
            position[i][pn]["ISXset"] += dISX
            position[i][pn]["ISYset"] += dISY
        log(f"NOTE: Re-anchor correction propagated to all targets of this branch: x = {round(dISX, 2)} um | y = {round(dISY, 2)} um")

def log(text, color=0, style=0):
    if text.startswith("DEBUG:") and not debug:
        return
    if text.startswith("NOTE:"):
        color = 4
    elif text.startswith("WARNING:"):
        color = 5
    elif text.startswith("ERROR:"):
        color = 2
        style = 1 
    elif text.startswith("DEBUG:"):
        color = 1
        if breakpoints:
            breakpoint()

    if sem.IsVersionAtLeast("40200", "20240205"):
        sem.SetNextLogOutputStyle(style, color)
    sem.EchoBreakLines(text)

def saveLog():
    """Save the log WITHOUT ever opening a file dialog, so an unattended acquisition is not blocked.

    SaveLog() with no argument saves to the current log file, but if no file is defined it asks the
    user for a filename - and a dialog in the middle of an Acquire at Items pass stops the batch. The
    file is therefore named explicitly from the target file's directory, the current date/time and
    the script version, and only the uniqueness suffix of SaveLog is left to SerialEM."""
    global logFileOpen
    if logFileOpen:
        sem.SaveLog()                                                                           # a file is defined, this saves without asking
        return
    logDir = curDir if "curDir" in globals() else sem.ReportDirectory()                         # curDir is only set once the targets file is found
    name = os.path.join(logDir, datetime.now().strftime("%Y%m%d_%H%M%S") + "_PACEtomo_v" + versionPACE)
    sem.SaveLog(0, name + ".log")                                                               # .log appended: otherwise SaveLog strips ".4" of the version as an extension
    logFileOpen = True

def breakpoint():
    """Breakpoint for debugging in SerialEM."""

    while not sem.KeyBreak():
        sem.Delay(0.1, "s")
    for i in range(5):
        if sem.KeyBreak("d"):
            dumpVars()
            break
        sem.Delay(0.1, "s")

def Tilt(tilt):
    def calcSSChange(x, z0):                                                                    # x = array(tilt, n0) => needs to be one array for optimize.curve_fit()
        return x[1] * (np.cos(np.radians(x[0])) - np.cos(np.radians(x[0] - increment))) - z0 * (np.sin(np.radians(x[0])) - np.sin(np.radians(x[0] - increment)))

    def calcFocusChange(x, z0):                                                                 # x = array(tilt, n0) => needs to be one array for optimize.curve_fit()
        return z0 * (np.cos(np.radians(x[0])) - np.cos(np.radians(x[0] - increment))) + x[1] * (np.sin(np.radians(x[0])) - np.sin(np.radians(x[0] - increment)))

    def trackArea():
        """The low dose area the tracking target is acquired in. setTrack/resetTrack used to assume Record,
        which is no longer the area the tracking target lives in when trackInView is on; they must follow the
        target's own area or they would apply the tracking exposure/mag to a set that is not being acquired."""
        if trackUseTrial:
            return "T"
        return targets[0].get("LDArea", "R")

    def setTrack():
        global trackMag, origMag
        ld_area = trackArea()
        if trackDefocus < maxDefocus:
            sem.SetDefocus(position[0][pn]["focus"] + trackDefocus - targetDefocus)
        if trackExpTime > 0:
            if tilt == startTilt:
                sem.SetExposure(ld_area, max(trackExpTime, zeroExpTime))
            else:
                sem.SetExposure(ld_area, trackExpTime)
        if trackMag > 0:
            if tilt == startTilt:
                origMag, *_ = sem.ReportMag()
                sem.UpdateLowDoseParams(ld_area)
            attempt = 0
            while sem.ReportMag()[0] == origMag:                                                # has to be checked, because Rec is sometimes not updated (JEOL)
                if attempt >= 10:
                    log("WARNING: Magnification could not be changed. Continuing with the same magnification for all tilt series.")
                    trackMag = 0
                    break
                sem.SetMag(trackMag)
                sem.GoToLowDoseArea(ld_area)
                attempt += 1
            sem.SetImageShift(position[0][pn]["ISXset"], position[0][pn]["ISYset"])
            if not recover:
                sem.ImageShiftByMicrons(0, SSchange)    

    def resetTrack():
        ld_area = trackArea()
        if trackExpTime > 0:
            sem.RestoreCameraSet(ld_area)
            if zeroExpTime > 0 and tilt == startTilt:
                sem.SetExposure(ld_area, zeroExpTime)
        if trackMag > 0:
            while sem.ReportMag()[0] != origMag:                                                # has to be checked, because Rec is sometimes not updated (JEOL)
                sem.SetMag(origMag)
                sem.GoToLowDoseArea(ld_area)

    global recover
    global prevPn, anchoredPns

    pn = 2 if tilt < startTilt else 1

    # Re-anchor the tracking target on the first image of each branch, while the tilt is still one step away from
    # the start tilt. Both branches need it, for the same reason: their first image is the only one that is not
    # aligned to an image of its own branch that was already checked. The negative branch's first image is aligned
    # to the startTilt image, which is unverified; the positive branch's first image is the START of its own
    # chain, so an error in the setpoint it inherits from the startTilt is carried into every following tilt. Up
    # to here only the negative branch was re-anchored, because the old hook fired on the branch CHANGE and the
    # positive branch's previous tilt is the start tilt itself - in the logs that asymmetry shows up as the
    # positive branch accumulating several times the alignment error of the negative one over the same range.
    # The hook runs before the tilt section below and leaves the stage at this angle; the tilt section then takes
    # its backlash approach to the very same angle, so the exposure is taken from the stage state it always is.
    # It is not run on a resumed run: the recovery path below has its own anchoring (align to the last tracking
    # image and pass the buffer shift on), and re-anchoring to the saved reference would mix the two.
    if not recover and switchAli and pn not in anchoredPns and tilt != startTilt and abs(tilt - startTilt) <= step:
        anchoredPns.add(pn)
        # Coming from the far end of the other branch (the actual first switch), the startTilt reference is
        # re-established before the move; the positive branch's first image follows the start tilt image
        # directly and already starts from that alignment.
        reanchorTracking(tilt, pn, verifyAtStart=prevPn is not None and prevPn != pn)
    prevPn = pn

    # Tilt if within tilt range, skip branch if not
    if -tiltLimit <= tilt <= tiltLimit:
        if tilt != startTilt:
            sem.TiltTo(tilt)
        skip_branch = False
    else:
        log(f"WARNING: Tilt angle [{tilt} degrees] could not be reached. This branch of the tilt series will be aborted.")
        skip_branch = True

    if tilt < startTilt:
        increment = -step
        if tilt - step >= -tiltLimit:
            sem.TiltBy(-step)
            sem.TiltTo(tilt)
        pn = 2
    else:
        if slowTilt and startTilt < tilt <= tiltLimit:                                                       # on bad stages, better to do backlash as well to enhance accuracy
            sem.TiltBy(-step)
            sem.TiltTo(tilt)
        increment = step
        pn = 1

    # After branch was determined, set branch to be skipped and return
    if skip_branch:
        for pos in range(len(position)):
            position[pos][pn]["skip"] = True
        return

    sem.Delay(delayTilt, "s")
    realTilt = float(sem.ReportTiltAngle())
    if debug:
        log(f"DEBUG: Stage tilt readback {round(realTilt, 2)} deg (commanded {round(tilt, 2)} deg, deviation {round(realTilt - tilt, 2)} deg)")

    if zeroExpTime > 0 and tilt == startTilt:
        sem.SetExposure("R", zeroExpTime)

    if recover:
        # preview align to last tracking TS
        mainTSFile = os.path.splitext(targets[0]["tsfile"])[0] + "_0_0.mrc" if tgtMontage else targets[0]["tsfile"]
        openOldFile(mainTSFile)
        sem.ReadFile(position[0][pn]["sec"], "O")                                               # read last image of position for AlignTo
        sem.SetDefocus(position[0][pn]["focus"])
        sem.SetImageShift(position[0][pn]["ISXset"], position[0][pn]["ISYset"])
        SSchange = 0                                                                            # needs to be defined for setTrack
        setTrack()
        if checkDewar: checkFilling()
        if trackUseTrial:
            sem.T()
        elif trackInView and targets[0].get("LDArea") == "V":
            sem.V()                                                                             # the tracking series is a View series with trackInView
        else:
            sem.L()
        alignTo("O", debug)
        bufISX, bufISY = sem.ReportISforBufferShift()
        sem.ImageShiftByUnits(position[0][pn]["ISXali"], position[0][pn]["ISYali"])             # remove accumulated buffer shifts to calculate alignment to initial startTilt image
        position[0][pn]["ISXset"], position[0][pn]["ISYset"], *_ = sem.ReportImageShift()
        for i in range(1, len(position)):
            position[i][pn]["ISXset"] += bufISX + position[0][pn]["ISXali"]                     # apply accumulated (stage dependent) buffer shifts of tracking TS to all targets
            position[i][pn]["ISYset"] += bufISY + position[0][pn]["ISYali"]
        resetTrack()
        sem.CloseFile()

        posStart = posResumed
    else:
        posStart = 0

    for pos in range(posStart, len(position)):
        log(f"\nTarget {pos + 1} / {len(position)}:", style=1)
        sem.SetStatusLine(2, "Target: " + str(pos + 1) + " / " + str(len(position)))
        if pos != 0 and position[pos][pn]["skip"]: 
            log(f"[{pos + 1}] was skipped on this branch.")
            continue
        mainTSFile = os.path.splitext(targets[pos]["tsfile"])[0] + "_0_0.mrc" if tgtMontage else targets[pos]["tsfile"]
        if tilt != startTilt:
            openOldFile(mainTSFile)
            sem.ReadFile(position[pos][pn]["sec"], "O")                                         # read last image of position for AlignTo
        else:
            if os.path.exists(os.path.join(curDir, mainTSFile)):
                # Close all files incase file to be renamed is currently open
                while sem.ReportFileNumber() > 0:
                    sem.CloseFile()
                os.replace(os.path.join(curDir, mainTSFile), os.path.join(curDir, mainTSFile) + "~")
                log("WARNING: Tilt series file already exists. Existing file was renamed.")
            sem.OpenNewFile(mainTSFile)
            # A View tracking series (trackInView) is aligned to its saved View reference instead of the
            # Preview one: the Preview reference is a Record-mag image of a different area, and matching a View
            # image against it is the cross-magnification step this mode avoids.
            if not tgtPattern and trackInView and targets[pos].get("LDArea") == "V" and "viewfile" in targets[pos].keys():
                sem.ReadOtherFile(0, "O", targets[pos]["viewfile"])                             # reads the View reference for the first AlignTo
            elif not tgtPattern and "tgtfile" in targets[pos].keys():
                # The first Record image is always aligned to the saved Preview (target) reference. Anything
                # else - a temporary reference taken from the setup Preview, or no alignment at all - would
                # start the series at a position that the saved reference says is wrong, and every following
                # tilt is chained to that first image.
                sem.ReadOtherFile(0, "O", targets[pos]["tgtfile"])                              # reads tgt file for first AlignTo instead

        sem.AreaForCumulRecordDose(pos + 1)                                                     # set area to accumulate record dose (counting from 1)

        # Change to given low dose area
        sem.GoToLowDoseArea(targets[pos]["LDArea"])

### Calculate and apply predicted shifts
        SSchange = 0                                                                            # only apply changes if not startTilt
        focuschange = 0
        if tilt != startTilt:
            SSchange = calcSSChange([realTilt, position[pos][pn]["n0"]], position[pos][pn]["z0"])
            focuschange = calcFocusChange([realTilt, position[pos][pn]["n0"]], position[pos][pn]["z0"])

        SSYprev = position[pos][pn]["SSY"]
        SSYpred = position[pos][pn]["SSY"] + SSchange

        focuscorrection = focusSlope * (tilt - startTilt)
        position[pos][pn]["focus"] += focuscorrection
        position[pos][pn]["focus"] -= focuschange

        sem.SetDefocus(position[pos][pn]["focus"])
        if zeroDefocus != 0 and tilt == startTilt:
            sem.ChangeFocus(zeroDefocus - maxDefocus)

        sem.SetImageShift(position[pos][pn]["ISXset"], position[pos][pn]["ISYset"])
        sem.ImageShiftByMicrons(0, SSchange)

        # Apply sliding offset along tilt axis throughout tilt series when collecting montage tilt series
        if tgtMontage and (tgtTrackMnt or pos != 0) and tgtMntXOffset > 0:
            mont_offset = np.array([tgtMntXOffset * 2 * (tilt - startTilt) / (maxTilt - minTilt), 0])
            sem.ImageShiftByMicrons(mont_offset)
        else:
            mont_offset = None

### Autofocus (optional) and tracking TS settings
        if pos == 0:
            if addAF and (tilt - startTilt) % (groupSize * step) == step and abs(tilt - startTilt) > step:
                # Focus at the tracking target's own position, in the Record area: G takes an optional #A that
                # says WHICH low dose area to focus with, and without it SerialEM uses the Focus area (F) - a
                # different position on the specimen. The measurement below corrects the focus of the whole
                # target group, so it has to be taken where the targets are, not where the Focus area points.
                # #A = -1 means "focus with the Record area", which also gives the higher magnification the
                # measurement needs; a View image cannot resolve the focus well enough. This is the same call
                # the fine Z correction uses. Autofocus and data acquisition are separate exposures, so with
                # trackInView this happens in R while the following image is still taken in V.
                # Autofocus images are measurements, not data: turn frame saving off for the focus area so they
                # leave no frame files behind, and restore the camera set afterwards.
                afFrameSavingOff = disable_frame_saving("R")
                try:
                    sem.G(-1, -1)
                    defocus, *_ = sem.ReportAutoFocus()
                finally:
                    if afFrameSavingOff:
                        sem.RestoreCameraSet("R")
                focuserror = float(defocus) - targetDefocus
                for i in range(0, len(position)):
                    position[i][pn]["focus"] -= focuserror
                sem.SetDefocus(position[pos][pn]["focus"])
                sem.GoToLowDoseArea(targets[pos]["LDArea"])                                          # G leaves the camera in R; go back to the acquisition area

            if trackUseTrial:
                sem.GoToLowDoseArea("T")

            setTrack()

### Record
        if checkDewar: checkFilling()
        checkValves()
        sem.SetFrameNameFormat(0, 0, 0x40)                                                      # turn off Sequential number
        sem.SetFrameNameFormat(0, 1, 0x400)                                                     # turn on tilt angle
        sem.SetFrameBaseName(0, 1, 0, os.path.splitext(targets[pos]["tsfile"])[0] + f"_tilt_{str(tiltStepCounter).zfill(3)}_angle")  # include collection order and tilt angle in frame name

        if beamTiltComp: 
            sem.AdjustBeamTiltforIS()
        sem.Delay(delayIS, "s")

        # Record image or given low dose area image
        if trackUseTrial and pos == 0:
            sem.T()
        elif targets[pos]["LDArea"] == "V":
            sem.View()
        elif targets[pos]["LDArea"] == "S":
            sem.Search()
        else:
            sem.R()
        sem.S()

        bufISXpre = 0                                                                           # only non 0 if two tracking images are taken
        bufISYpre = 0
        corrASX = corrASY = None                                                            # residual after the alignment of this tilt, only set if an alignment was performed
        if tilt != startTilt or (not tgtPattern and ("tgtfile" in targets[pos].keys() or (trackInView and targets[pos].get("LDArea") == "V" and "viewfile" in targets[pos].keys()))):   # align to previous image if it exists (on the start tilt: to the saved reference)
            if pos != 0: 
                sem.LimitNextAutoAlign(alignLimit)                                              # gives maximum distance for AlignTo to avoid runaway tracking
            alignTo("O", debug)
            if trackTwice and pos == 0:                                                         # track twice if alignLimit for tracking area is surpassed
                ASX, ASY = sem.ReportAlignShift()[4:6]
                if abs(ASX) > alignLimit * 1000 or abs(ASY) > alignLimit * 1000:
                    bufISXpre, bufISYpre = sem.ReportISforBufferShift()                         # have to be added only to ISset but not ISali (since ali only considers the IS chain of ali images)
                    if trackUseTrial:
                        sem.T()
                    elif targets[pos]["LDArea"] == "V":
                        sem.View()
                    if targets[pos]["LDArea"] == "S":
                        sem.Search()
                    else:
                        sem.R()
                    sem.S()
                    alignTo("O", debug)
            corrASX, corrASY = sem.ReportAlignShift()[4:6]                                      # residual after the last alignment of this tilt (nm), for the log

        bufISX, bufISY = sem.ReportISforBufferShift()

        # Subtract montage offset if given
        if mont_offset is not None:
            bufISX, bufISY = np.array([bufISX, bufISY]) - ss2isMatrix @ mont_offset

        sem.ImageShiftByUnits(position[pos][pn]["ISXali"], position[pos][pn]["ISYali"])         # remove accumulated buffer shifts to calculate alignment to initial startTilt image

        if beamTiltComp: 
            sem.RestoreBeamTilt()

        position[pos][pn]["ISXset"], position[pos][pn]["ISYset"], *_ = sem.ReportImageShift()
        position[pos][pn]["SSX"], position[pos][pn]["SSY"] = sem.ReportSpecimenShift()

        # Collect surrounding tiles for montage tilt series
        if tgtMontage and (tgtTrackMnt or pos != 0):
            sem.ImageShiftByUnits(-bufISX - position[pos][pn]["ISXali"], -bufISY - position[pos][pn]["ISYali"]) # reset shifts to already taken center image
            for i in range(-(tgtMntSize[0] // 2), tgtMntSize[0] // 2 + 1):
                for j in range(-(tgtMntSize[1] // 2), tgtMntSize[1] // 2 + 1):
                    if i == j == 0: continue
                    if tilt != startTilt:
                        openOldFile(os.path.splitext(targets[pos]["tsfile"])[0] + "_" + str(i) + "_" + str(j) + ".mrc")
                    else:
                        sem.OpenNewFile(os.path.splitext(targets[pos]["tsfile"])[0] + "_" + str(i) + "_" + str(j) + ".mrc")

                    montX, montY = (i - i * tgtMntOverlap) * min([camX, camY]), (j - j * tgtMntOverlap) * min([camX, camY])
                    pixelShiftFromCenter = f"{montX} {montY}"

                    # Apply sliding offset along tilt axis throughout tilt series
                    if tgtMntXOffset > 0:
                        # Adjust x shift by tgtMntXOffset [microns at max tilt] by fraction of tilt series along SSX
                        montX, montY = np.array([montX, montY]) + ss2cMatrix @ np.array([tgtMntXOffset * 2 * (tilt - startTilt) / (maxTilt - minTilt), 0])

                    sem.ImageShiftByPixels(montX, montY)
                    if tgtMntFocusCor:
                        montSSX, montSSY = c2ssMatrix @ np.array([montX, montY])

                        # With sample geometry (needs to be tested)
                        correctedFocus = (position[pos][pn]["focus"]
                                          - np.cos(np.radians(realTilt)) * np.tan(np.radians(pretilt))
                                          * (np.cos(np.radians(rotation)) / np.cos(np.radians(realTilt)) * montSSY
                                             - np.sin(np.radians(rotation)) * montSSX)
                                          - np.tan(np.radians(realTilt)) * montSSY) 
                        # Without sample geometry
                        #correctedFocus = position[pos][pn]["focus"] - np.tan(np.radians(realTilt)) * montSSY

                        sem.SetDefocus(correctedFocus)
                    if beamTiltComp: 
                        sem.AdjustBeamTiltforIS()
                    sem.Delay(delayIS, "s")
                    if trackUseTrial and pos == 0:
                        sem.T()
                    elif targets[pos]["LDArea"] == "V":
                        sem.View()
                    elif targets[pos]["LDArea"] == "S":
                        sem.Search()
                    else:
                        sem.R()
                    sem.S()

                    mont_SSX, mont_SSY = sem.ReportSpecimenShift()

                    sem.ImageShiftByPixels(-montX, -montY)
                    if beamTiltComp: 
                        sem.RestoreBeamTilt()

                    # Add shift to all montage tilt series mdoc files for auto stitching
                    if extendedMdoc:
                        sem.AddToAutodoc("PixelShiftFromCenter", pixelShiftFromCenter)
                        writeAutodoc()

                    sem.CloseFile()

        position[pos][pn]["focus"] -= focuscorrection                                           # remove correction or it accumulates

        dose = sem.ImageConditions("A")[0]
        if dose > 0:
            sem.AccumulateRecordDose(dose)
            position[pos][1]["dose"] += dose
            position[pos][2]["dose"] += dose

        if pos == 0:                                                                            # apply measured shifts of first/tracking position to other positions
            for i in range(1, len(position)):
                position[i][pn]["ISXset"] += bufISX + bufISXpre + position[pos][pn]["ISXali"]   # apply accumulated (stage dependent) buffer shifts of tracking TS to all targets
                position[i][pn]["ISYset"] += bufISY + bufISYpre + position[pos][pn]["ISYali"]
                if tilt == startTilt:                                                           # also save shifts from startTilt image for second branch since it will alignTo the startTilt image
                    position[i][2]["ISXset"] += bufISX + bufISXpre
                    position[i][2]["ISYset"] += bufISY + bufISYpre
            if tilt == startTilt:                                                               # do not forget about 0 position
                position[0][2]["ISXset"] += bufISX + bufISXpre
                position[0][2]["ISYset"] += bufISY + bufISYpre

            resetTrack()

        position[pos][pn]["ISXali"] += bufISX
        position[pos][pn]["ISYali"] += bufISY
        if tilt == startTilt:                                                                   # save alignment of first tilt to tgt file for the second branch
            position[pos][2]["ISXali"] += bufISX
            position[pos][2]["ISYali"] += bufISY

        aErrX, aErrY = is2ssMatrix @ np.array([position[pos][pn]["ISXali"], position[pos][pn]["ISYali"]])

        log(f"[{pos + 1}] Prediction: y = {round(SSYpred, 3)} microns | z = {round(position[pos][pn]['focus'], 3)} microns | z0 = {round(position[pos][pn]['z0'], 3)} microns")
        log(f"[{pos + 1}] Reality: y = {round(position[pos][pn]['SSY'], 3)} microns")
        log(f"[{pos + 1}] Focus change: {round(focuschange, 3)} microns | Focus correction: {round(focuscorrection, 3)} microns")
        log(f"[{pos + 1}] Alignment error: x = {round(aErrX * 1000)} nm | y = {round(aErrY * 1000)} nm")
        if corrASX is not None:                                                                 # per-tilt correction and post-alignment residual (stage vs tracking diagnostics)
            corrX, corrY = is2ssMatrix @ np.array([bufISX + bufISXpre, bufISY + bufISYpre])
            log(f"[{pos + 1}] Correction: x = {round(corrX, 2)} um | y = {round(corrY, 2)} um | Post-alignment residual: x = {round(corrASX, 0)} nm | y = {round(corrASY, 0)} nm")        

### Monitor off-target
        aErrNorm = np.hypot(aErrX, aErrY) * 1000                                                  # residual alignment error with respect to the startTilt reference in nm
        if aErrNorm > maxAlignError:
            position[pos][pn]["offCount"] += 1
            if pos == 0:                                                                          # tracking target: everything depends on it, only warn
                log(f"WARNING: Tracking target is off by {round(aErrNorm)} nm at {tilt} deg ({'positive' if pn == 1 else 'negative'} branch), exceeding maxAlignError ({maxAlignError} nm) (streak {position[pos][pn]['offCount']}/3).")
                if position[pos][pn]["offCount"] >= 3:
                    log(f"WARNING: Persistent tracking deviation: tracking target has been off target for {position[pos][pn]['offCount']} consecutive tilts. Tracking or prediction may be unreliable.")
            else:                                                                                 # data target: stop collecting this branch if it is off target
                log(f"WARNING: Target [{pos + 1}] is off by {round(aErrNorm)} nm at {tilt} deg ({'positive' if pn == 1 else 'negative'} branch), exceeding maxAlignError ({maxAlignError} nm). This branch will be aborted.")
                position[pos][pn]["skip"] = True
        else:
            position[pos][pn]["offCount"] = 0        

### Calculate new z0

        ddy = position[pos][pn]["SSY"] - SSYprev
        if (tilt == startTilt or
                (ignoreNegStart and pn == 2 and len(position[pos][pn]["shifts"]) == 0) or
                recover or
                (resumePN == 1 and tilt == resumePlus + step and pos < posResumed) or
                (resumePN == 1 and tilt == resumeMinus - step) or
                (resumePN == 2 and tilt == resumeMinus - step and pos < posResumed) or
                (resumePN == 2 and tilt == resumePlus + step)):        
                # ignore shift if first image or first shift of second branch or first image after resuming run (all possible conditions)
            ddy = calcSSChange([realTilt, position[pos][pn]["n0"]], position[pos][pn]["z0"])

        position[pos][pn]["shifts"].append(ddy)
        position[pos][pn]["angles"].append(realTilt)

        if len(position[pos][pn]["shifts"]) > dataPoints:
            position[pos][pn]["shifts"].pop(0)
            position[pos][pn]["angles"].pop(0)

        fitAngles = [position[pos][pn]["n0"] for i in range(0, len(position[pos][pn]["angles"]))]
        position[pos][pn]["z0"], cov = optimize.curve_fit(calcSSChange,
                                                          np.vstack((position[pos][pn]["angles"], fitAngles)),
                                                          position[pos][pn]["shifts"], p0=(position[pos][pn]["z0"]))
        position[pos][pn]["z0"] = position[pos][pn]["z0"][0]

        # CTF fitting is skipped for a View tracking series: its defocus search range comes from the Record
        # defocus settings, so fitting a View image either fails or returns a value that means nothing, and a
        # bad value would be fed into refineGeo, which then overwrites z0 for every target. A tracking series
        # is not reconstructed from, so there is nothing to lose by skipping it.
        skipCtf = trackInView and pos == 0
        if doCtfFind and not skipCtf:
            try:
                sem.NoMessageBoxOnError(1)
                cfind = sem.CtfFind("A", (min(maxDefocus, trackDefocus) - 2), min(-0.2, minDefocus + 2))
                log(f"[{pos + 1}] CtfFind: {round(cfind[0], 3)} microns ({round(cfind[-1], 2)} A)")
            except:
                log(f"WARNING: CtfFind crashed on {targets[pos]['tsfile']} section {int(sem.ReportFileZsize()) - 1}. Trying to continue...")
            finally:
                sem.NoMessageBoxOnError(0)

        if doCtfPlotter and not skipCtf:
            try:
                sem.NoMessageBoxOnError(1)
                cplot = sem.Ctfplotter("A", (min(maxDefocus, trackDefocus) - 2), min(-0.2, minDefocus + 2), 1, 0, pretilt)
                log(f"[{pos + 1}] Ctfplotter: {round(cplot[0], 3)} microns")
            except:
                log(f"WARNING: Ctfplotter crashed on {targets[pos]['tsfile']} section {int(sem.ReportFileZsize()) - 1}. Trying to continue...")
            finally:
                sem.NoMessageBoxOnError(0)

        if refineGeo and tilt == startTilt and not skipCtf:
            if doCtfPlotter:
                geo[0].append(position[pos][pn]["SSX"])
                geo[1].append(position[pos][pn]["SSY"])
                geo[2].append(cplot[0])
            elif doCtfFind and len(cfind) > 5:
                if cfind[5] < fitLimit:                                                         # save vectors for refineGeo only if CTF fit has reasonable resolution
                    geo[0].append(position[pos][pn]["SSX"])
                    geo[1].append(position[pos][pn]["SSY"])
                    geo[2].append(cfind[0])

        position[pos][pn]["sec"] = int(sem.ReportFileZsize()) - 1                               # save section number for next alignment

        # progress = collected images * (positions - skipped positions) + current position - skipped positions scaled assuming homogeneous distribution of skipped positions
        progress = position[pos][pn]["sec"] * (len(position) - skippedTgts) + pos - skippedTgts * pos / len(position) + 1
        percent = round(100 * (progress / maxProgress), 1)
        bar = '#' * int(percent / 2) + '_' * (50 - int(percent / 2))
        if percent - resumePercent > 0:
            remTime = int((sem.ReportClock() - startTime - dewarFillTime) / (percent - resumePercent) * (100 - percent) / 60)
        else:
            remTime = "?"
        log(f"Progress: |{bar}| {percent} % ({remTime} min remaining)")

        if extendedMdoc:
            sem.AddToAutodoc("SpecimenShift", str(position[pos][pn]["SSX"]) + " " + str(position[pos][pn]["SSY"]))
            sem.AddToAutodoc("EucentricOffset", str(position[pos][pn]["z0"]))
            if tgtMontage:
                sem.AddToAutodoc("PixelShiftFromCenter", "0 0")
            if doCtfFind and not skipCtf:
                sem.AddToAutodoc("CtfFind", str(cfind[0]))
            if doCtfPlotter and not skipCtf:
                sem.AddToAutodoc("Ctfplotter", str(cplot[0]))
            writeAutodoc()

        sem.CloseFile()

### Abort conditions
        if np.linalg.norm(np.array([position[pos][pn]["SSX"], position[pos][pn]["SSY"]], dtype=float)) > imageShiftLimit - alignLimit:
            position[pos][pn]["skip"] = True
            log(f"WARNING: Target [{pos + 1}] is approaching the image shift limit. This branch will be aborted.")

        if minCounts > 0:
            meanCounts = sem.ReportMeanCounts()
            # Use the exposure of the area this target is actually acquired in: with trackInView the tracking
            # target is in View, and comparing its View counts against the Record exposure would report a dose
            # rate that is too high by the ratio of the two exposure times.
            expTime, *_ = sem.ReportExposure(targets[pos]["LDArea"])
            if meanCounts / expTime < minCounts:
                position[pos][pn]["skip"] = True
                log(f"WARNING: Target [{pos + 1}] was too dark. This branch will be aborted.")

        if tilt >= maxTilt or tilt <= minTilt:
            position[pos][pn]["skip"] = True
            if maxTilt - startTilt != abs(minTilt - startTilt):
                log(f"WARNING: Target [{pos + 1}] has reached the final tilt angle. This branch will be aborted.")            

        updateTargets(runFileName, targets, position, position[pos][pn]["sec"], pos)    

    if zeroExpTime > 0 and tilt == startTilt:
        sem.RestoreCameraSet("R")

    if recover:
        recover = False    

def tiltSchemeOrder(startTilt, minTilt, maxTilt, step, groupSize):
    """Tilt angles in acquisition order, exactly as the loop below produces them. With freeStartTilt the
    first three exposures are startTilt, startTilt - step and startTilt + step before the grouped scheme,
    so the first branch switch happens at the smallest angles; otherwise the order is startTilt first,
    then groupSize images up and groupSize images down, repeating. Angles outside [minTilt, maxTilt] are
    left out, which is what the loop achieves by skipping a branch once it reaches the end of the range."""
    branchsteps = max(maxTilt - startTilt, abs(minTilt - startTilt)) / groupSize / step
    order = [startTilt]
    plusTilt = minusTilt = startTilt
    if freeStartTilt:
        if startTilt - step >= minTilt:
            order.append(startTilt - step)
            minusTilt = startTilt - step
        if startTilt + step <= maxTilt:
            order.append(startTilt + step)
            plusTilt = startTilt + step
    for i in range(int(np.ceil(branchsteps))):
        for j in range(groupSize):
            plusTilt += step
            if minTilt <= plusTilt <= maxTilt:
                order.append(plusTilt)
        for j in range(groupSize):
            minusTilt -= step
            if minTilt <= minusTilt <= maxTilt:
                order.append(minusTilt)
    return order

def logTiltScheme(resumeFrom=0):
    """Write the tilt scheme of this run to the log before the acquisition starts: the angle order, how
    many images that is, and where each branch ends. The per-image lines during the run only show the
    current angle, so this is the one place where the whole sequence can be checked at a glance.
    resumeFrom > 0 marks a resumed run: its remaining order is rebuilt from the saved run file and the
    measured tilts, so only the position it resumes at is logged instead of a predicted remainder."""
    order = tiltSchemeOrder(startTilt, minTilt, maxTilt, step, groupSize)
    if freeStartTilt:
        log(f"Tilt scheme: {len(order)} images, {startTilt} deg first, then {startTilt - step} and {startTilt + step} deg (free start), then groups of {groupSize} up and down")
    else:
        log(f"Tilt scheme: {len(order)} images, {startTilt} deg first, then groups of {groupSize} up and down")
    log("    " + " ".join([str(int(angle)) if float(angle).is_integer() else str(angle) for angle in order]))
    plusEnd = max([angle for angle in order if angle >= startTilt], default=startTilt)
    minusEnd = min([angle for angle in order if angle <= startTilt], default=startTilt)
    log(f"Branch ends: positive {plusEnd} deg, negative {minusEnd} deg")
    if plusEnd != maxTilt or minusEnd != minTilt:
        log(f"WARNING: The scheme does not reach the configured range ({minTilt} to {maxTilt} deg): it ends at {minusEnd} and {plusEnd} deg. Check that startTilt and step divide the range evenly.")
    if resumeFrom > 0:
        log(f"Resuming after image {resumeFrom} of {len(order)}; the remaining order is rebuilt from the saved run file, so it can differ from the list above.")

def dumpVars(filename):
    output = "# PACEtomo settings from " + datetime.now().strftime("%d.%m.%Y %H:%M:%S") + "\n"
    save = False
    for var in globals():                                                                       # globals() is ordered by creation, start and end points might have to be adjusted if script changes
        if var == "sem":                                                                        # first var after settings vars
            break
        if save:
            output += var + " = " + str(globals()[var]) + "\n"
        if var == "SEMflush":                                                                   # last var before settings vars
            save = True
    with open(filename + "_settings.txt", "w") as f:
        f.write(output)

######## END FUNCTIONS ########

# Adjust user settings
sem.SetProperty("ImageShiftLimit", imageShiftLimit)
tiltLimit = sem.ReportProperty("MaximumTiltAngle")

sem.SetUserSetting("DriftProtection", 1)
sem.SetUserSetting("ShiftToTiltAxis", 1)
sem.SetNewFileType(0)                                                                           # set file type to mrc in case user changed default file type
sem.SetFrameBaseName(0, 1, 0, "PACEtomo_setup")                                                 # change frame name at start to avoid overwriting in case sets other than Record save frames

# Warnings
log(f"DEBUG: Tilt limit is: {tiltLimit}")
if (maxTilt > tiltLimit or minTilt < -tiltLimit) and sem.IsVariableDefined("warningTiltAngle") == 0:
    sem.Pause("WARNING: Tilt angles go beyond +/- 70 degrees. Most stage limitations do not allow for symmetrical tilt series with these values!")
    sem.SetPersistentVar("warningTiltAngle", "")

if int(sem.ReportAxisPosition("F")[0]) != 0 and sem.IsVariableDefined("warningFocusArea") == 0:
    sem.Pause("WARNING: Position of Focus area is not 0! Please set it to 0 to autofocus on the tracking target!")
    sem.SetPersistentVar("warningFocusArea", "")

tiltAxisOffset = sem.ReportTiltAxisOffset()[0]
if float(tiltAxisOffset) == 0 and sem.IsVariableDefined("warningTAOffset") == 0:
    sem.Pause("WARNING: No tilt axis offset was set! Please run the PACEtomo_measureOffset script to determine appropiate tilt axis offset.")
    sem.SetPersistentVar("warningTAOffset", "")

# Saving SerialEM setup
sem.SaveSettings()
sem.SaveNavigator()

sem.SuppressReports()
if beamTiltComp:                                                                                # check if there is a calibration saved, throws error if not
    sem.ReportComaVsISmatrix()
if tgtPattern:                                                                                  # initialize in case tgts file contains values
    vecA0 = vecA1 = vecB0 = vecB1 = size = None

### Find target file
sem.ReportNavItem()
navID = int(sem.GetVariable("navIndex"))
navNote = sem.GetVariable("navNote")
fileStem, fileExt = os.path.splitext(navNote)
curDir = sem.ReportDirectory()

if fileStem != "" and fileExt == ".txt":
    tf = sorted(glob.glob(os.path.join(curDir, fileStem + ".txt")))                             # find  tgts file
    tfr = sorted(glob.glob(os.path.join(curDir, fileStem + "_run??.txt")))                      # find run files but not copied tgts file
    tf.extend(tfr)                                                                              # only add run files to list of considered files
    while tf == []:
        searchInput = sem.YesNoBox("\n".join(["Target file not found! Please choose the directory containing the target file!", "WARNING: All future target files will be searched here!"]))
        if searchInput == 0:
            sem.Exit()
        sem.UserSetDirectory("Please choose the directory containing the target file!")
        curDir = sem.ReportDirectory()
        tf = sorted(glob.glob(os.path.join(curDir, fileStem + ".txt")))                         # find  tgts file
        tfr = sorted(glob.glob(os.path.join(curDir, fileStem + "_run??.txt")))                  # find run files but not copied tgts file
        tf.extend(tfr)                                                                          # only add run files to list of considered files
else:
    sem.OKBox("The navigator item note does not contain a target file. Make sure to setup PACEtomo targets using the selectTargets script and select the Navigator item marked to be acquired!")
    sem.Exit()

# Check if frame folder is set reasonably
if sem.ReportCameraProperty(0, "K2Type") > 0:
    framePath = sem.ReportFrameSavingPath()
    framePar = os.path.abspath(os.path.join(framePath, os.pardir))
    curPar = os.path.abspath(os.path.join(curDir, os.pardir))
    if (framePath == "NONE" or (framePath not in curDir and curDir not in framePath and framePar not in curDir and curPar not in framePath)) and sem.IsVariableDefined("warningFramePath") == 0:
        sem.Pause("WARNING: Current frame path (" + framePath + ") does not seem plausible or camera does not save frames.")
        sem.SetPersistentVar("warningFramePath", "")
else:
    log("WARNING: Camera frame path could not be obtained for your camera.")

sem.SaveLogOpenNew(navNote.split("_tgts")[0])
logFileOpen = True                                                                              # a log file is now defined, so saveLog() saves without asking for a name

log(f"PACEtomo Version {versionPACE}", color=5, style=1)
sem.ProgramTimeStamps()

# Open last tgts or tgts_run file and read contents
targets, savedRun, resume, geoPoints = parseTargets(tf[-1])

# Sanity check of settings
if maxDefocus > minDefocus:
    minDefocus, maxDefocus = maxDefocus, minDefocus
if maxTilt < minTilt:
    minTilt, maxTilt = maxTilt, minTilt
if (maxTilt - startTilt) % step != 0 or (startTilt - minTilt) % step != 0:
    maxTilt = round(int((maxTilt - startTilt) / step) * step + startTilt, 1)
    minTilt = round(int((minTilt - startTilt) / step) * step + startTilt, 1)
    print(f"WARNING: Tilt increment does not divide evenly into tilt range. Tilt range will be adjusted to: {minTilt}, {maxTilt}")
if tgtMntSize[0] % 2 != 1 or tgtMntSize[1] % 2 != 1:
    if tgtMntSize[0] % 2 != 1: tgtMntSize[0] += 1
    if tgtMntSize[1] % 2 != 1: tgtMntSize[1] += 1
    print(f"WARNING: Montage size must be odd to accommodate image on target center. Montage size will be adjusted to: {tgtMntSize}")

### Recovery data
recoverInput = 0
recover = False
realign = False
if savedRun != False and (resume["sec"] > 0 or resume["pos"] > 0):
    recoverInput = sem.YesNoBox("The target file contains recovery data. Do you want to attempt to continue the acquisition? Tracking accuracy might be impacted.")
    if recoverInput == 1:
        recover = True
        while sem.ReportFileNumber() > 0:
            sem.CloseFile()

        stageX, stageY, stageZ = sem.ReportStageXYZ()
        if abs(stageX - float(targets[0]["stageX"])) > 1.0 or abs(stageY - float(targets[0]["stageY"])) > 1.0: # test if stage was moved (with 1 micron wiggle room)
            userRealign = sem.YesNoBox("It seems that the stage was moved since stopping acquisition. Do you want to realign to the tracking target before resuming? This will also reset prediction parameters reducing tracking accuracy.")    
            realign = True if userRealign == 1 else False
    else:
        sem.AllowFileOverwrite(1)

### Start setup
dumpVars(os.path.splitext(os.path.basename(tf[-1]))[0])                                         # write settings vars to text file

sem.ResetClock()

targetDefocus = maxDefocus                                                                      # use highest defocus for tracking TS
sem.SetTargetDefocus(targetDefocus)

# Collect exposure settings
expTime = sem.ReportExposure("R")[0]

if recover:
    log("##### Recovery attempt of PACEtomo with parameters: #####", style=1)
else:
    log("##### Starting new PACEtomo with parameters: #####", style=1)
log(f"Start: {startTilt} deg - Min/Max: {minTilt}/{maxTilt} deg ({step} deg increments)")
log(f"Data points used: {dataPoints}")
log(f"Target defocus range (min/max/step): {minDefocus}/{maxDefocus}/{stepDefocus}")
log(f"Sample pretilt (rotation): {pretilt} ({rotation})")
log(f"Tilt axis offset: {round(tiltAxisOffset, 3)}")
log(f"Focus correction slope: {focusSlope}")
log(f"Exposure time per tilt: {round(expTime, 3)} s (total: {round(expTime * int((maxTilt - minTilt) / step), 3)} s)")

if trackMag > 0:
    log("WARNING: A magnification offset for the tracking target changes the Low Dose Record mode temporarily. Please double-check your Record mode in case the script is stopped prematurely or crashes!")

if startTilt * pretilt > 0:
    log("WARNING: Start tilt and pretilt have the same sign! If you want to compensate for the pretilt, the start tilt should have the opposite sign!")

branchsteps = max(maxTilt - startTilt, abs(minTilt - startTilt)) / groupSize / step

### Create run file
counter = 1
while os.path.exists(os.path.join(curDir, fileStem + "_run" + str(counter).zfill(2) + ".txt")):
    counter += 1
runFileName = os.path.join(curDir, fileStem + "_run" + str(counter).zfill(2) + ".txt")

### Flash the FEG for this target group
# One run of this script is one target group (one Acquire at Items pass), and this is the only place the gun is
# flashed: at the very start, BEFORE the group's first image. The old hook sat at the end of the tilt-series loop,
# i.e. between two targets of the same group, so the targets that followed a flash were acquired under a different
# emission than the ones before it.
# The check has to stay here and not further down: Tilt(startTilt) is called in the fresh-run branch below and
# takes the group's first image, so a flash placed after it would leave that first image, and the whole start-tilt
# anchor every other image is chained to, on the old emission.
#   - flashInterval (hours) alone decides, counted from the last flash in the persistent variable PACEfegTime.
#     There is deliberately NO unconditional flash: one run of the script is one target group, and a group is
#     often repeated within minutes - a STOP and a new Acquire at Items after noticing a wrong setting, a
#     re-collection of a single group, a crash and restart. Flashing on each of those would wear the tip with no
#     benefit, because only minutes have passed since the last one. The only exception is the very first flash
#     ever, when PACEfegTime does not exist yet and the emission's age is genuinely unknown.
#   - A dewar refill flashes as part of the refill (checkFilling) where the gun is idle anyway.
# On a Krios (cryoARM = False) the interval is not used: SerialEM's FlashingAdvised decides, because a flash that
# is not advisable cannot be forced there.
FEG_FLASHED_BEFORE_GROUP = checkColdFEG()
if FEG_FLASHED_BEFORE_GROUP:
    log("NOTE: The gun was flashed before this target group, so all its tilt series start from the same emission.")

### Initial actions
if not recover:
    log("Moving to target area...")

    sem.MoveToNavItem(navID)
    if moveGroupZ:                                                                           # every target group has its own eucentric Z
        _, _, _, groupZ, *_ = sem.ReportOtherItem(navID)                                     # tracking Navigator item of this group (index, stage X, Y, Z, item type)
        groupZ = float(groupZ)
        curX, curY, curZ = sem.ReportStageXYZ()
        if groupZ == 0:                                                                      # SerialEM convention: an item Z of 0 means that no Z was assigned
            log(f"WARNING: The tracking Navigator item [{navID}] of this target group has no Z (0 um)! Keeping the current stage Z ({round(curZ, 2)} um).")
        elif abs(curZ - groupZ) > fineZTol:                                                  # a whole-group Z offset is out of reach of the residual Z correction below
            log(f"Moving to the Z of this target group: {round(curZ, 2)} um -> {round(groupZ, 2)} um (Navigator item [{navID}]).")
            sem.MoveStageTo(curX, curY, groupZ)
        else:
            log(f"Stage Z is already at the Z of this target group ({round(curZ, 2)} um, Navigator item [{navID}]).")

    if fineZ:
        log("Correcting residual eucentric Z at the tracking target...")                         # residual correction only (the lamella height is set beforehand, e.g. with z_by_v)
        totalZcorr = 0                                                                           # accumulate the applied corrections for the final report
        try:
            sem.GoToLowDoseArea("R")                                                             # always measure in the Record area...
            sem.SetEucentricFocus(1)                                                             # ...at standard focus, so the defocus readout is 0 (error suppressed if not calibrated)
            disable_record_frame_saving()                                                        # the autofocus images below must not be saved as frames
            for eucIter in range(10):                                                            # fine eucentric Z like Z_byV with fineMag=1
                sem.G(-1, -1)                                                                    # measure defocus in the Record low-dose area (at 0 defocus)
                defocus, *_ = sem.ReportAutoFocus()
                neededZ = defocus - eucentricTargetDefocus
                log(f"Eucentric Z iteration {eucIter + 1}: defocus {round(defocus, 2)} um, correction {round(neededZ, 2)} um")
                if abs(neededZ) < fineZTol:                                                      # converged
                    break
                sem.MoveStage(0, 0, -neededZ)                                                    # move Z to null the defocus error
                totalZcorr += neededZ
            sem.UpdateItemZ()
            log(f"NOTE: Total residual Z correction at the tracking target: {round(totalZcorr, 2)} um")  # small values confirm the lamella was eucentric before the map
        finally:
            sem.RestoreCameraSet("R")                                                            # undo the frame saving change
            sem.SetEucentricFocus(1)                                                             # standard focus while still in R, BEFORE entering V, so the View area defocus offset applies relative to it
            sem.GoToLowDoseArea("V")
    else:
        log("NOTE: Skipping the eucentric Z correction (fineZ = False). The lamella eucentric height has to be set on the map before target selection (e.g. with the z_by_v script).")
    log("Realigning to target 1...")

    
    if alignToP:
        x, y, binning, exp, *_ = sem.ImageProperties("P")
        sem.SetExposure("V", exp)
        sem.SetBinning("V", int(binning))
        sem.V()
        sem.CropCenterToSize("A", int(x), int(y))
        alignTo("P", debug)
        sem.RestoreCameraSet("V")
        if refineVec and tgtPattern and size is not None:
            if float(sem.ReportDefocus()) < -50:
                log("WARNING: Large defocus offsets for View can cause additional offsets in image shift upon mag change.")
            size = int(size)
            log("Refining target pattern...")
            sem.GoToLowDoseArea("R")
            ISX0, ISY0, *_ = sem.ReportImageShift()
            SSX0, SSY0 = sem.ReportSpecimenShift()
            log(f"Vector A: ({vecA0}, {vecA1})")
            shiftx = size * vecA0
            shifty = size * vecA1
            sem.ImageShiftByMicrons(shiftx, shifty)

            sem.V()
            alignTo("P", debug)
            sem.GoToLowDoseArea("R")

            SSX, SSY = sem.ReportSpecimenShift()
            SSX -= SSX0
            SSY -= SSY0        
            if np.linalg.norm([shiftx - SSX, shifty - SSY]) > 0.5:
                log("WARNING: Refined vector differs by more than 0.5 microns! Original vectors will be used.")
            else:
                vecA0, vecA1 = (round(SSX / size, 4), round(SSY / size, 4))
                log(f"Refined vector A: ({vecA0}, {vecA1})")

                sem.SetImageShift(ISX0, ISY0)                                                   # reset IS to center position
                log(f"Vector B: ({vecB0}, {vecB1})")
                shiftx = size * vecB0
                shifty = size * vecB1
                sem.ImageShiftByMicrons(shiftx, shifty)

                sem.V()
                alignTo("P", debug)
                sem.GoToLowDoseArea("R")

                SSX, SSY = sem.ReportSpecimenShift()
                SSX -= SSX0
                SSY -= SSY0
                if np.linalg.norm([shiftx - SSX, shifty - SSY]) > 0.5:
                    log("WARNING: Refined vector differs by more than 0.5 microns! Original vectors will be used.")
                else:
                    vecB0, vecB1 = (round(SSX / size, 4), round(SSY / size, 4))
                    log(f"Refined vector B: ({vecB0}, {vecB1})")

                    targetNo = 0
                    for i in range(-size,size+1):
                        for j in range(-size,size+1):
                            if i == j == 0: continue
                            targetNo += 1
                            SSX = i * vecA0 + j * vecB0
                            SSY = i * vecA1 + j * vecB1
                            targets[targetNo]["SSX"] = str(SSX)
                            targets[targetNo]["SSY"] = str(SSY)
                    log("NOTE: Target pattern was overwritten using refined vectors.")
            sem.SetImageShift(ISX0, ISY0)                                                       # reset IS to center position
    else:
        #sem.RealignToOtherItem(navID, 1) # <= sometimes unreliable
        realignTo(nav_id=navID, target=targets[0])

    resetISAlignToLimit(targets[0])                                                              # zero residual IS at the tracking target (once per exposure group)

    if measureGeo:
        log("Measuring geometry...")
        if int(round(float(sem.ReportTiltAngle()))) != 0:
            sem.TiltTo(0)
        if len(geoPoints) > 0 and "SSX" in geoPoints[0].keys():                                 # if there are geo points in tgts file, adjust format from dict to list
            geoPoints = [[point["SSX"], point["SSY"]] for point in geoPoints]
        if len(geoPoints) < 3 and tgtPattern and size is not None:
            if size > 1:
                geoPoints.append([0.5 * (vecA0 + vecB0), 0.5 * (vecA1 + vecB1)])
            geoPoints.append([(size - 0.5) * (vecA0 + vecB0), (size - 0.5) * (vecA1 + vecB1)])
            geoPoints.append([(size - 0.5) * (vecA0 - vecB0), (size - 0.5) * (vecA1 - vecB1)])
            geoPoints.append([(size - 0.5) * (-vecA0 + vecB0), (size - 0.5) * (-vecA1 + vecB1)])
            geoPoints.append([(size - 0.5) * (-vecA0 - vecB0), (size - 0.5) * (-vecA1 - vecB1)])

        # Clean geo_points beyond image shift limit
        geoPoints = [point for point in geoPoints if np.linalg.norm(np.array([point[0], point[1]], dtype=float)) < imageShiftLimit]

        if len(geoPoints) >= 3:
            geoXYZ = [[], [], []]
            sem.GoToLowDoseArea("R")
            ISX0, ISY0, *_ = sem.ReportImageShift()
            geoFrameSavingOff = disable_frame_saving("R")                                       # geometry autofocus images are measurements, not data
            try:
                for i in range(len(geoPoints)):
                    sem.ImageShiftByMicrons(geoPoints[i][0], geoPoints[i][1])
                    # #A = -1 focuses with the Record area, i.e. at the position the image shift just moved to. With
                    # the bare G(-1) SerialEM would use the Focus area (F) instead, which is a fixed spot on the
                    # specimen, so every point of the geometry measurement would be measured in the same wrong place.
                    sem.G(-1, -1)
                    defocus, *_ = sem.ReportAutoFocus()
                    drift = sem.ReportFocusDrift()
                    if abs(defocus) >= 0.01 and np.linalg.norm(drift) >= 0.01:
                        geoXYZ[0].append(geoPoints[i][0])
                        geoXYZ[1].append(geoPoints[i][1])
                        geoXYZ[2].append(defocus)
                    else:
                        log("WARNING: Measured defocus is 0. This geo point will not be considered.")
                    sem.SetImageShift(ISX0, ISY0)                                               # reset IS to center position
            finally:
                if geoFrameSavingOff:
                    sem.RestoreCameraSet("R")
            if len(geoXYZ[0]) >= 3:
                ##########
                # Source: https://math.stackexchange.com/q/99317
                # subtract out the centroid and take the SVD, extract the left singular vectors, the corresponding left singular vector is the normal vector of the best-fitting plane
                svd = np.linalg.svd(geoXYZ - np.mean(geoXYZ, axis=1, keepdims=True))
                left = svd[0]
                norm = left[:, -1]
                ##########        
                log(f"Fitted plane into cloud of {len(geoXYZ[0])} points ({len(geoPoints) - len(geoXYZ[0])} discarded).")
                log(f"Normal vector: {norm}")

                # Errors
                errors = []
                for point in zip(*geoXYZ):
                    errors.append(np.dot(norm, point - np.mean(geoXYZ, axis=1)) ** 2)
                log(f"Fitting error: {np.mean(errors)}")

                if debug:
                    log("DEBUG:\nGeo points [x, y, z, err]:")
                    for point in zip(*geoXYZ, errors):
                        log(f"# {point}", color=1)

                # Calculate pretilt and rotation
                sign = 1 if norm[1] <= 0 else -1
                pretilt = round(sign * np.degrees(np.arccos(norm[2])), 1)
                log(f"Estimated pretilt: {pretilt} degrees", style=1)
                rotation = round(-np.degrees(np.arctan(norm[0]/norm[1])), 1)
                log(f"Estimated rotation: {rotation} degrees", style=1)

                if startTilt * pretilt > 0:
                    log("WARNING: Start tilt and pretilt have the same sign! If you want to compensate for the pretilt, the start tilt should have the opposite sign!")
            else:
                log("WARNING: Not enough geo points could be checked successfully. Geometry could not be measured.")
        else:
            log("WARNING: Not enough geo points were defined. Geometry could not be measured.")

    if autoStartTilt or tiltTargets != 0:
        startTiltOri = startTilt
        if tiltTargets != 0:
            # Use tilt at which targets were selected as startTilt
            startTilt = tiltTargets
        elif autoStartTilt:
            # Adjust start tilt to compensate for measured pretilt
            startTilt = -int(round(np.degrees(np.arctan(np.sin(np.radians(pretilt)) * np.cos(np.radians(rotation)) / np.cos(np.radians(pretilt))))))
        maxTilt = np.clip(maxTilt - startTiltOri + startTilt, -int(tiltLimit), int(tiltLimit))
        minTilt = np.clip(minTilt - startTiltOri + startTilt, -int(tiltLimit), int(tiltLimit))

        log("WARNING: Automatically adjusted tilt series parameters!")
        log(f"Start: {startTilt} deg - Min/Max: {minTilt}/{maxTilt} deg ({step} deg increments)", style=1)

        # Update branch steps
        branchsteps = max(maxTilt - startTilt, abs(minTilt - startTilt)) / groupSize / step

    log("Tilting to start tilt angle...")
    curX, curY, curZ = sem.ReportStageXYZ()                                                        # diagnostic: stage state when entering the tilt section (reported before any motion/acquisition)
    log(f"Stage position on entering tilt section: X = {round(curX, 2)} | Y = {round(curY, 2)} | Z = {round(curZ, 2)} | tilt = {round(float(sem.ReportTiltAngle()), 2)}")
    # backlash correction
    sem.V()
    sem.Copy("A", "O")

    curTilt = int(round(float(sem.ReportTiltAngle())))

    # Walk up if necessary
    while abs(startTilt - curTilt) > 10:
        log(f"Walk-up: tilting from {curTilt} to {curTilt + (10 if startTilt > 0 else -10)} deg...")  # always logged so a stuck stage is visible
        sem.TiltTo(curTilt + (10 if startTilt > 0 else -10))
        sem.V()
        alignTo("O", debug)
        sem.V()
        sem.Copy("A", "O")
        curTilt = int(round(float(sem.ReportTiltAngle())))

    log(f"Backlash approach to start tilt: {startTilt - step} deg, then {startTilt} deg...")        # always reached from below, so the stage backlash is taken out
    sem.TiltTo(startTilt - step)
    sem.TiltTo(startTilt)

    sem.V()
    alignTo("O", debug)
    sem.GoToLowDoseArea("R")

    # The tracking target is the anchor for every following tilt and every target: its Image shift is
    # inherited by all of them, and it is the one target that the setup loop below does not re-align
    # (i != 0). Its position therefore has to be verified against the View reference saved during target
    # selection right here, at the start tilt, with the same tolerance the data targets get.
    if not tgtPattern and "viewfile" in targets[0].keys():
        log("Verifying the tracking target against its saved View reference at the start tilt...")
        for trackAlignTry in range(max(1, int(tgtAlignTries))):                                 # refines: each attempt starts from the shift the previous one converged to
            sem.ReadOtherFile(0, "O", targets[0]["viewfile"])
            sem.V()
            alignTo("O", debug)
            ASX, ASY = sem.ReportAlignShift()[4:6]
            trackErr = float(np.hypot(ASX, ASY))
            log(f"Tracking target alignment (View) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")
            if trackErr <= tgtAlignTol:
                break
            log(f"WARNING: Tracking target is {round(trackErr)} nm from its saved View reference, exceeding the {tgtAlignTol} nm tolerance. Retrying...")
        else:
            log(f"WARNING: The tracking target could not be aligned to its saved View reference within {tgtAlignTol} nm ({round(trackErr)} nm) after {max(1, int(tgtAlignTries))} attempts. Collecting anyway, but every target inherits this offset - check the tracking reference or the stage.")
        sem.GoToLowDoseArea(targets[0].get("LDArea", "R") if trackInView else "R")

    if not tgtPattern and previewAli and not (trackInView and targets[0].get("LDArea") == "V"):
        log("Tilt section: loading the tracking map into buffer O...")
        sem.LoadOtherMap(navID, "O")                                                            # preview ali before first tilt image is taken
        log("Tilt section: acquiring an image to match the tracking map...")
        sem.AcquireToMatchBuffer("O")                                                           # in case view image was saved for tracking target
        log("Tilt section: aligning to the tracking map...")
        alignTo("O", debug)

    log("Tilt section: reporting image shift and specimen shift...")
    ISX0, ISY0, *_ = sem.ReportImageShift()
    SSX0, SSY0 = sem.ReportSpecimenShift()

    log("Tilt section: running full autofocus (focus to target)...")
    # #A = -1 focuses with the Record area instead of the Focus area (F), so the full autofocus is done at the
    # tracking target's own position at the high magnification. Without it, SerialEM uses the F conset, which is
    # a different spot on the specimen - the focus0 derived from it would then be the focus of another place.
    # Frame saving is off around it: this autofocus takes several images and none of them is data.
    fullAF = disable_frame_saving("R")
    try:
        sem.G(1, -1)
        focus0 = float(sem.ReportDefocus())
    finally:
        if fullAF:
            sem.RestoreCameraSet("R")
    log(f"Tilt section: autofocus done, focus0 = {round(focus0, 2)} um")
    positionFocus = focus0                                                                      # set maxDefocus as focus0 and add focus steps in loop
    minFocus0 = focus0 - maxDefocus + minDefocus

    # Get defocus offsets for LD Areas
    focus_offset_LD = {}
    focus_offset_LD["R"] = 0
    focus_offset_LD["V"] = sem.ReportLDDefocusOffset("V")
    focus_offset_LD["S"] = sem.ReportLDDefocusOffset("S")

    sem.GoToLowDoseArea("R")
    s2ssMatrix = np.array(sem.StageToSpecimenMatrix(0)).reshape((2, 2))
    is2ssMatrix = np.array(sem.ISToSpecimenMatrix(0)).reshape((2, 2))
    ss2isMatrix = np.array(sem.SpecimenToISMatrix(0)).reshape((2, 2))
    camX, camY, *_ = sem.CameraProperties()
    c2ssMatrix = np.array(sem.CameraToSpecimenMatrix(0)).reshape((2, 2))
    ss2cMatrix = np.array(sem.SpecimenToCameraMatrix(0)).reshape((2, 2))
    if debug:
        log("DEBUG: Conversion matrices:")
        log(f"    Stage to Specimen: {s2ssMatrix}", color=1)
        log(f"    IS to Specimen: {is2ssMatrix}", color=1)
        log(f"    Image to Specimen: {c2ssMatrix}", color=1)
        log(f"    Specimen to Camera: {ss2cMatrix}", color=1)

    if previewAli:
        sem.SetDefocus(min(focus0, focus0 - 5 - targetDefocus))                                 # set defocus for Preview to at least -5 micron
### Target setup
    log(f"Setting up {len(targets)} targets...")

    # The tracking target exists to be tracked: it is the anchor every other target's image shift is chained to,
    # so it wants the largest field of view and the least dose, not the best resolution. With trackInView it is
    # acquired in the View low dose area instead of Record - the View mag sees a much wider area, so the same
    # specimen movement is a smaller fraction of the frame and the correlation is less likely to run out of
    # overlap. Only the acquisition area changes: its reference (viewfile) and its .mrc chain are the same
    # files as before, so nothing else in the script has to know about the switch.
    # A View tracking series cannot be CTF-fitted with the Record search range, so CTF fitting is skipped for it
    # (see skipCtf below). That is not a conflict with the defocus measurement: the defocus of the tracking
    # target is taken by the AUTOFOCUS in R at the tracking position - a separate exposure from the acquisition -
    # which is what addAF and the full autofocus before the tilt section use. So trackInView does not need to be
    # overridden for a defocus task; the two steps simply use different low dose areas, which is exactly how it
    # should work.
    measuresDefocus = bool(doCtfFind or doCtfPlotter or refineGeo)
    if trackInView and measuresDefocus:
        enabled = [name for name, on in (("doCtfFind", doCtfFind), ("doCtfPlotter", doCtfPlotter), ("refineGeo", refineGeo)) if on]
        log(f"NOTE: trackInView is on and this run measures defocus ({', '.join(enabled)}), so CTF fitting and refineGeo are skipped for the tracking target: its series is acquired in View, and a CTF search range taken from the Record settings does not apply to a View image. The defocus of the tracking target itself is still measured by the Record autofocus at its position (G -1 -1), which is a separate exposure from the acquisition and is unaffected by trackInView.")

    if trackInView and len(targets) > 0 and not targets[0].get("skip") == "True":
        if "LDArea" in targets[0].keys() and targets[0]["LDArea"] != "V":
            log(f"NOTE: trackInView is on, so the tracking target is acquired in the View low dose area (it was '{targets[0]['LDArea']}'). Its field of view is larger; its autofocus still runs in Record at the same position. The data targets are unaffected.")
        elif "LDArea" not in targets[0].keys():
            log("NOTE: trackInView is on, so the tracking target is acquired in the View low dose area instead of Record. Its field of view is larger; its autofocus still runs in Record at the same position. The data targets are unaffected.")
        targets[0]["LDArea"] = "V"
        # The tracking series is kept as a plain .mrc stack - it is the alignment chain and the resume anchor -
        # but its frames are not worth the disk and write time, since no reconstruction is ever made from a
        # tracking series. SetDoseFracParams takes #D (dose fractionation) before #S (frame saving) and #D cannot
        # be read back, so turning saving off cleanly means leaving dose fractionation alone and only touching
        # frame saving; if the call is not available the run continues with frames, which is harmless.
        if all(t.get("LDArea") == "V" for t in targets[1:] if t.get("skip") != "True"):
            log("WARNING: trackInView is on and every target is in the View area, so turning frame saving off for View would affect the data targets too. Frames are left as they are.")
        else:
            try:
                sem.SetDoseFracParams("V", 0, 0)                                                # #D unchanged, frame saving off for the View set
                log("NOTE: Frame saving is off for the tracking series (View set). Its .mrc stack is still written, since it is the alignment chain and the resume anchor.")
            except Exception as e:
                log(f"WARNING: Could not turn off frame saving for the View set ({e}). The tracking series will save frames as before.")
        if "tgtfile" in targets[0].keys():
            log("NOTE: The tracking target's Preview (tgtfile) reference is not used for a View tracking series; its saved View reference (viewfile) is the anchor.")

    posTemplate = {"SSX": 0, "SSY": 0, "focus": 0, "z0": 0, "n0": 0, "shifts": [], "angles": [], "ISXset": 0, "ISYset": 0, "ISXali": 0, "ISYali": 0, "dose": 0, "sec": 0, "offCount": 0, "skip": False}
    position = []
    skippedTgts = 0
    for i, tgt in enumerate(targets):
        position.append([])
        position[-1].append(copy.deepcopy(posTemplate))

        log(f"Target {i + 1}...")
        skip = False
        if "skip" in tgt.keys() and tgt["skip"] == "True":
            log(f"WARNING: Target [{str(i + 1).zfill(3)}] was set to be skipped.")
            skip = True
        if "SSX" not in tgt.keys() and "stageX" in tgt.keys():                                  # if SS coords are missing but stage coords are present, calc SS coords
            tgt["SSX"], tgt["SSY"] = s2ssMatrix @ np.array([float(tgt["stageX"]) - float(targets[0]["stageX"]), float(tgt["stageY"]) - float(targets[0]["stageY"])])
        if np.linalg.norm(np.array([tgt["SSX"], tgt["SSY"]], dtype=float)) > imageShiftLimit - alignLimit:
            log(f"WARNING: Target [{str(i + 1).zfill(3)}] is too close to the image shift limit. This target will we skipped.")
            skip = True

        if skip: 
            position[-1][0]["skip"] = True
            position[-1].append(copy.deepcopy(position[-1][0]))
            position[-1].append(copy.deepcopy(position[-1][0]))
            skippedTgts += 1
            continue

        # Set default LDArea to Record
        if "LDArea" not in tgt.keys():
            tgt["LDArea"] = "R"

        if tiltTargets == 0:
            tiltScaling = np.cos(np.radians(pretilt * np.cos(np.radians(rotation)) + startTilt)) / np.cos(np.radians(pretilt * np.cos(np.radians(rotation)))) # stretch shifts from 0 tilt to startTilt
        else:
            tiltScaling = 1
        log(f"DEBUG: Tilt scaling to start tilt [{startTilt}]: {tiltScaling}")

        sem.ImageShiftByMicrons(float(tgt["SSX"]), float(tgt["SSY"]) * tiltScaling)             # apply relative shifts to find out absolute IS after realign to item
        if (previewAli or viewAli):                                                             # adds initial dose, but makes sure start tilt image is on target
            # Up to tgtAlignTries attempts to centre the target within tgtAlignTol. AlignTo reports the residual of
            # the image it is given, so re-running it on an already corrected position refines the result instead
            # of repeating it. (Resetting to the nominal setpoint first, as the old single retry did, threw away
            # the correction that had just been measured and reproduced the same answer - the retry could only ever
            # win by luck.) Each attempt restarts from the closest position found so far, so a wandering
            # correlation cannot drag the target away from a close position it has already reached, and a run that
            # hits the end of AlignTo's search range does not end on its worst attempt.
            # The tolerance is a stopping criterion, not a reason to give up: failing it costs another attempt,
            # never the target, so all tgtAlignTries are used unless one of them gets inside the tolerance.
            bestErr = np.inf
            bestIS = None
            converged = False
            for tgtAlignTry in range(max(1, int(tgtAlignTries))):
                if tgtAlignTry > 0:
                    log(f"NOTE: Retrying the target alignment (attempt {tgtAlignTry + 1} of {max(1, int(tgtAlignTries))})...")
                    if bestIS is not None:                                                      # restart from the closest position found so far, not from the last attempt
                        sem.GoToLowDoseArea(tgt["LDArea"])
                        sem.SetImageShift(float(bestIS[0]), float(bestIS[1]))
                ASX = ASY = 0                                                                   # no alignment performed, nothing to check
                if alignToP:
                    x, y, binning, exp, *_ = sem.ImageProperties("P")
                    sem.SetExposure("V", exp)
                    sem.SetBinning("V", int(binning))
                    sem.V()
                    sem.CropCenterToSize("A", int(x), int(y))
                    alignTo("P", debug)
                    ASX, ASY = sem.ReportAlignShift()[4:6]
                    sem.RestoreCameraSet("V")
                    log(f"Target alignment (P) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")
                else:
                    if "viewfile" in tgt.keys() and viewAli and i != 0:                         # skip for tracking target since it was already aligned after tilt to startTilt   
                        sem.ReadOtherFile(0, "O", tgt["viewfile"])                              # reads view file for first AlignTo instead
                        sem.V()
                        alignTo("O", debug)
                        ASX, ASY = sem.ReportAlignShift()[4:6]
                        log(f"Target alignment (View) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")    
                    if "tgtfile" in tgt.keys() and previewAli and tgt["LDArea"] == "R":                
                        sem.ReadOtherFile(0, "O", tgt["tgtfile"])                               # reads tgt file for first AlignTo instead
                        sem.L()
                        alignTo("O", debug)
                        _, _, ASX, ASY = sem.ReportAlignShift()[2:6]
                        log(f"Target alignment (Prev) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")
                    elif "viewfile" in tgt.keys() and previewAli and tgt["LDArea"] != "V":
                        # Use align between mags to align preview image to view image
                        if not viewAli:
                            #sem.GoToLowDoseArea("V")                                           # If ReadOtherFile while in Record, pixel size of Record is used and AlignBetweenMags fails (seems to be fixed in 4.2beta from 14.08.2024)
                            sem.ReadOtherFile(0, "O", tgt["viewfile"])                          # reads view file for first AlignTo instead
                        else:
                            # If View image was already aligned, take new centered View image at startTilt and use as reference instead
                            sem.V()
                            sem.Copy("A", "O")
                        
                        # Check defocus offset
                        if tgt["LDArea"] == "R":
                            sem.GoToLowDoseArea("R")                                            # Switch to R before applying defocus offset to not mess with potential mP/nP offsets between View and Rec
                            defocus_offset = max(-10, sem.ReportLDDefocusOffset("V"))
                            if defocus_offset != 0:
                                sem.ChangeFocus(defocus_offset)                                 # Higher defocus for better correlation, but max at 10 to avoid major distortions
                            sem.L()
                        elif tgt["LDArea"] == "S":
                            sem.Search()
                        sem.AlignBetweenMags("O", -1, -1, -1)
                        _, _, ASX, ASY = sem.ReportAlignShift()[2:6]
                        defocus_offset = max(-10, sem.ReportLDDefocusOffset("V"))
                        if defocus_offset != 0:
                            sem.ChangeFocus(-defocus_offset)                                    # Reset focus
                        log(f"Target alignment (Pv2V) error in X | Y: {round(ASX, 0)} nm | {round(ASY, 0)} nm")           

                tryY = float(np.hypot(ASX, ASY))
                if tryY < bestErr:                                                              # keep the closest attempt, so a diverging run ends on its best position
                    # Read the shift in the same low dose area the final ISXset/ISYset is read in (below).
                    # ReportImageShift is adjusted for the low dose area shift, so a value taken in View after a
                    # View alignment is on a different basis than the one stored for the tilt series.
                    sem.GoToLowDoseArea(tgt["LDArea"])
                    bestErr = tryY
                    bestIS = sem.ReportImageShift()[:2]
                else:
                    log(f"NOTE: Attempt {tgtAlignTry + 1} did not get closer than the best so far ({round(tryY)} nm vs {round(bestErr)} nm); the next attempt starts again from that best position.")
                if tryY <= tgtAlignTol:                                                         # residual alignment error is within tolerance
                    converged = True
                    break
                log(f"WARNING: Target alignment error ({round(tryY)} nm) exceeds tolerance ({tgtAlignTol} nm).")
            if not converged:                                                                   # target could not be centered within tolerance
                log(f"WARNING: Target [{str(i + 1).zfill(3)}] could not be centered at startTilt within tolerance ({tgtAlignTol} nm) (best: {round(bestErr)} nm).")
                if bestIS is not None and bestErr < np.inf:
                    sem.GoToLowDoseArea(tgt["LDArea"])                                          # same area the value was read in, so SetImageShift restores the position it measured
                    sem.SetImageShift(float(bestIS[0]), float(bestIS[1]))                       # fall back to the closest attempt instead of the last one
                if i == 0:
                    log("WARNING: Continuing with the tracking target despite the large alignment error.")
                else:
                    log("WARNING: This target will be skipped.")
                    position[-1][0]["skip"] = True                                              # plus and minus branch are copies of this position

            sem.GoToLowDoseArea(tgt["LDArea"])
        ISXset, ISYset, *_ = sem.ReportImageShift()
        SSX, SSY = sem.ReportSpecimenShift()
        sem.GoToLowDoseArea(targets[0]["LDArea"])                                               # Apply image shifts in center position LD area (necessary?)
        sem.SetImageShift(ISX0, ISY0)                                                           # reset IS to center position    

        z0_ini = np.tan(np.radians(pretilt)) * (np.cos(np.radians(rotation)) * float(tgt["SSY"]) - np.sin(np.radians(rotation)) * float(tgt["SSX"]))
        correctedFocus = positionFocus - z0_ini * np.cos(np.radians(startTilt)) - float(tgt["SSY"]) * np.sin(np.radians(startTilt)) + focus_offset_LD[tgt["LDArea"]]  # correctedFocus = focus0 - z0 * cos(startTilt) - SSY * sin(startTilt) + defocus offset for LDArea

        position[-1][0]["SSX"] = float(SSX)
        position[-1][0]["SSY"] = float(SSY)
        position[-1][0]["focus"] = correctedFocus
        position[-1][0]["z0"] = z0_ini                                                          # offset from eucentric height (will be refined during collection)
        position[-1][0]["n0"] = float(tgt["SSY"])                                               # offset from tilt axis
        position[-1][0]["ISXset"] = float(ISXset)
        position[-1][0]["ISYset"] = float(ISYset)

        if np.linalg.norm(np.array([ISXset - ISX0, ISYset - ISY0], dtype=float)) > imageShiftLimit - alignLimit:   # check the actual image shift after alignment
            log(f"WARNING: Target [{str(i + 1).zfill(3)}] has an image shift of {round(float(np.linalg.norm(np.array([ISXset - ISX0, ISYset - ISY0]))), 2)} um, too close to the image shift limit ({imageShiftLimit} um). This target will be skipped.")
            if i == 0:
                log("WARNING: Continuing with the tracking target despite the large image shift.")
            else:
                position[-1][0]["skip"] = True                                                   # plus and minus branch are copies of this position
                skippedTgts += 1

        position[-1].append(copy.deepcopy(position[-1][0]))                                     # plus and minus branch start with same values
        position[-1].append(copy.deepcopy(position[-1][0]))

        position[-1][1]["n0"] -= taOffsetPos
        position[-1][2]["n0"] -= taOffsetNeg

        positionFocus += stepDefocus                                                            # adds defocus step between targets and resets to initial defocus if minDefocus is surpassed
        if positionFocus > minFocus0: positionFocus = focus0

### Start tilt
    log("Start tilt series...", style=1)
    logTiltScheme()                                                                             # the whole angle order up front, before the first image of this run
    log(f"Tilt step 1 out of {int((maxTilt - minTilt) / step + 1)} ({startTilt} deg)...")
    sem.SetStatusLine(1, f"Tilt step: 1 / {int((maxTilt - minTilt) / step + 1)}")

    dewarFillTime = 0
    maxProgress = ((maxTilt - minTilt) / step + 1) * (len(position) - skippedTgts)
    resumePercent = 0
    startTime = sem.ReportClock()

    geo = [[], [], []]

    posResumed = -1                                                                             # defaults for the shift-ignore conditions in Tilt() before any image is taken
    resumePN = 0
    resumePlus = resumeMinus = startTilt
    plustilt = minustilt = startTilt
    tiltStepCounter = 1
    Tilt(startTilt)

    if freeStartTilt:
        if startTilt - step >= minTilt:                                                         # take the first step of the negative branch as 2nd exposure...
            tiltStepCounter += 1
            sem.SetStatusLine(1, f"Tilt step: {tiltStepCounter} / {int((maxTilt - minTilt) / step + 1)}")
            log(f"\nTilt step {tiltStepCounter} out of {int((maxTilt - minTilt) / step + 1)} ({startTilt - step} deg)...", style=1)
            Tilt(startTilt - step)
            minustilt = startTilt - step
        if startTilt + step <= maxTilt:                                                         # ...and the first step of the positive branch as 3rd exposure, so the first branch switch is only 2 * step
            tiltStepCounter += 1
            sem.SetStatusLine(1, f"Tilt step: {tiltStepCounter} / {int((maxTilt - minTilt) / step + 1)}")
            log(f"\nTilt step {tiltStepCounter} out of {int((maxTilt - minTilt) / step + 1)} ({startTilt + step} deg)...", style=1)
            Tilt(startTilt + step)
            plustilt = startTilt + step

    if refineGeo:
        if len(geo[2]) >= 3:                                                                    # if number of points > 3: fit z = a * x + b * y
            log("Refining geometry...")
            log(f"{len(geo[2])} usable CtfFind results found.")
            if len(geo[2]) >= parabolTh:                                                        # if number of points > 6: fit z = a * x + b * y + c * (x**2) + d * (y**2) + e * x * y
                log("Fitting paraboloid...")
                geoF = geoPara
            else:                            
                log("Fitting plane...")
                geoF = geoPlane

            p, cov = optimize.curve_fit(geoF, [geo[0], geo[1]], [z - geo[2][0] for z in geo[2]])

            ss = 0
            for i in range(0, len(geo[2])):
                ss += (geo[2][i] - geo[2][0] - geoF([geo[0][i], geo[1][i]], *p))**2
            rmse = np.sqrt(ss / len(geo[2]))

            log("Fit parameters: " + " # ".join(p.astype(str)))
            log(f"RMSE: {round(rmse, 3)}")

            for pos in range(0, len(position)):                                                 # calculate and adjust refined z0
                zs = geoF([position[pos][1]["SSX"], position[pos][1]["SSY"]], *p)
                z0_ref = position[pos][1]["z0"] + zs * np.cos(np.radians(startTilt)) + position[pos][1]["SSY"] * np.sin(np.radians(startTilt))

                position[pos][1]["z0"] = z0_ref
                position[pos][2]["z0"] = z0_ref
        else: 
            log(f"WARNING: Not enough reliable CtfFind results ({len(geo[2])}) to refine geometry. Continuing with initial geometry model.")

    startstep = 0
    substep = [0, 0]
    posResumed = -1
    resumePN = 0

### Recovery attempt
else:
    if realign:
        sem.MoveToNavItem(navID)
        if alignToP:
            x, y, binning, exp, *_ = sem.ImageProperties("P")
            sem.SetExposure("V", exp)
            sem.SetBinning("V", int(binning))
            sem.V()
            sem.CropCenterToSize("A", int(x), int(y))
            alignTo("P", debug)
            sem.RestoreCameraSet("V")
        elif realignToItem:                                                                 # same choice as in a fresh run, so the setting is not misleading
            sem.RealignToOtherItem(navID, 1)
        else:
            realignTo(nav_id=navID, target=targets[0])
        resetISAlignToLimit(targets[0])                                                     # zero residual IS at the tracking target (once per exposure group)
    position = []
    skippedTgts = 0
    for pos in range(len(targets)):
        position.append([{},{},{}])
        for i in range(2):
            position[-1][i+1]["SSX"] = float(savedRun[pos][i]["SSX"])
            position[-1][i+1]["SSY"] = float(savedRun[pos][i]["SSY"])
            position[-1][i+1]["focus"] = float(savedRun[pos][i]["focus"])
            position[-1][i+1]["z0"] = float(savedRun[pos][i]["z0"])
            position[-1][i+1]["n0"] = float(savedRun[pos][i]["n0"])
            if savedRun[pos][i]["shifts"] != "" and not realign:
                position[-1][i+1]["shifts"] = [float(shift) for shift in savedRun[pos][i]["shifts"].split(",")]
            else:
                position[-1][i+1]["shifts"] = []
            if savedRun[pos][i]["angles"] != "" and not realign:
                position[-1][i+1]["angles"] = [float(angle) for angle in savedRun[pos][i]["angles"].split(",")]
            else:
                position[-1][i+1]["angles"] = []
            position[-1][i+1]["ISXset"] = float(savedRun[pos][i]["ISXset"])
            position[-1][i+1]["ISYset"] = float(savedRun[pos][i]["ISYset"])
            position[-1][i+1]["ISXali"] = float(savedRun[pos][i]["ISXali"])
            position[-1][i+1]["ISYali"] = float(savedRun[pos][i]["ISYali"])
            position[-1][i+1]["offCount"] = 0
            position[-1][i+1]["dose"] = float(savedRun[pos][i]["dose"])
            position[-1][i+1]["sec"] = int(savedRun[pos][i]["sec"])
            position[-1][i+1]["skip"] = True if savedRun[pos][i]["skip"] == "True" or targets[pos]["skip"] == "True" else False

        sem.AreaForCumulRecordDose(pos + 1)                                                     # set dose accumulator to highest recorded prior dose
        sem.AccumulateRecordDose(max(position[-1][1]["dose"], position[-1][2]["dose"]))

        if targets[pos]["skip"] == "True":
            skippedTgts += 1

    # Figure out start values for branch loops relative to the collected sequence: with freeStartTilt
    # there are 3 exposures before the loops (0, -step, +step), otherwise only the startTilt exposure
    loopOffset = 3 if freeStartTilt else 1
    loopImg = resume["sec"] - loopOffset                                                          # index of the collected image within the loop sequence
    if loopImg < 0:                                                                              # ran stopped during the initial exposures
        startstep = 0
        substep = [0, 0]
    else:
        startstep = loopImg // (2 * groupSize)
        loopSubstep = loopImg % (2 * groupSize)
        substep = [min(loopSubstep, groupSize), loopSubstep // (groupSize + 1)]

    resumePN = 0                                                                                 # defaults for the shift-ignore conditions in case a branch was not started yet
    resumePlus = resumeMinus = startTilt

    if savedRun[resume["pos"]][0]["angles"] != "":
        realTilt = float(savedRun[resume["pos"]][0]["angles"].split(",")[-1])
        if np.floor(realTilt) % step == 0:                                                          # necessary because angles array was switched to realTilt
            lastTilt = np.floor(realTilt)
        else:
            lastTilt = np.ceil(realTilt)
        plustilt = resumePlus = lastTilt                                                            # obtain last angle from savedRun in case position["angles"] was reset
        if substep[0] < groupSize:                                                                  # subtract step when stopped during positive branch
            plustilt -= step
            resumePN = 1                                                                            # indicator which branch was interrupted
            sem.TiltTo(plustilt)
    else:
        plustilt = resumePlus = startTilt + (step if freeStartTilt else 0)                          # positive branch not started yet, resume with its first tilt
    if savedRun[pos][1]["angles"] != "":
        realTilt = float(savedRun[resume["pos"]][1]["angles"].split(",")[-1])
        if np.floor(realTilt) % step == 0:                                                      # necessary because angles array was switched to realTilt
            lastTilt = np.floor(realTilt)
        else:
            lastTilt = np.ceil(realTilt)
        minustilt = resumeMinus = lastTilt
        if substep[0] == groupSize:                                                             # add step when stopped during negative branch
            minustilt += step
            resumePN = 2
            sem.TiltTo(minustilt)
    else:
        minustilt = resumeMinus = startTilt - (step if freeStartTilt else 0)
        resumePN = 1

    posResumed = resume["pos"] + 1
    tiltStepCounter = resume["sec"]

    dewarFillTime = 0
    maxProgress = ((maxTilt - minTilt) / step + 1) * (len(position) - skippedTgts)
    # progress = collected images * (positions - skipped positions) + current position - skipped positions scaled assuming homogeneous distribution of skipped positions
    progress = resume["sec"] * (len(position) - skippedTgts) + resume["pos"] - skippedTgts * resume["pos"] / len(position)
    resumePercent = round(100 * (progress / maxProgress), 1)

    sem.GoToLowDoseArea("R")
    origMag, *_ = sem.ReportMag()
    s2ssMatrix = np.array(sem.StageToSpecimenMatrix(0)).reshape((2, 2))
    is2ssMatrix = np.array(sem.ISToSpecimenMatrix(0)).reshape((2, 2))
    camX, camY, *_ = sem.CameraProperties()
    c2ssMatrix = np.array(sem.CameraToSpecimenMatrix(0)).reshape((2, 2))
    ss2cMatrix = np.array(sem.SpecimenToCameraMatrix(0)).reshape((2, 2))
    if debug:
        log("DEBUG: Conversion matrices:")
        log(f"    Stage to Specimen: {s2ssMatrix}", color=1)
        log(f"    IS to Specimen: {is2ssMatrix}", color=1)
        log(f"    Image to Specimen: {c2ssMatrix}", color=1)
        log(f"    Specimen to Camera: {ss2cMatrix}", color=1)

    focus0 = (position[0][1]["focus"] + position[0][2]["focus"]) / 2                            # get estimate for original microscope focus value by taking average of both branches of tracking target

    if freeStartTilt and loopImg < 0:                                                           # ran stopped during the initial exposures: (re-)take them before the loops
        if resume["sec"] == 0:
            tiltStepCounter = 1                                                                 # only the startTilt exposure was collected
        if resume["sec"] < 2:
            tiltStepCounter += 1
            log(f"\nTilt step {tiltStepCounter} out of {int((maxTilt - minTilt) / step + 1)} ({startTilt - step} deg)...", style=1)
            Tilt(startTilt - step)
        if resume["sec"] < 3:
            tiltStepCounter += 1
            log(f"\nTilt step {tiltStepCounter} out of {int((maxTilt - minTilt) / step + 1)} ({startTilt + step} deg)...", style=1)
            Tilt(startTilt + step)
        plustilt = startTilt + step
        minustilt = startTilt - step

    startTime = sem.ReportClock()


### Tilt series
if recover:
    logTiltScheme(resume["sec"])                                                                # a resumed run reaches the loop directly; a fresh one logged it before its start tilt image
for i in range(startstep, int(np.ceil(branchsteps))):
    for j in range(substep[0], groupSize):
        plustilt += step
        if all([pos[1]["skip"] for pos in position]): continue
        tiltStepCounter += 1
        log(f"\nTilt step {tiltStepCounter} out of {int((maxTilt - minTilt) / step + 1)} ({plustilt} deg)...", style=1)
        sem.SetStatusLine(1, f"Tilt step: {tiltStepCounter} / {int((maxTilt - minTilt) / step + 1)}")
        Tilt(plustilt)
    for j in range(substep[1], groupSize):
        minustilt -= step
        if all([pos[2]["skip"] for pos in position]): continue
        tiltStepCounter += 1
        log(f"\nTilt step {tiltStepCounter} out of {int((maxTilt - minTilt) / step + 1)} ({minustilt} deg)...", style=1)
        sem.SetStatusLine(1, f"Tilt step: {tiltStepCounter} / {int((maxTilt - minTilt) / step + 1)}")
        Tilt(minustilt)
    substep = [0, 0]                                                                            # reset sub steps after recovery

### Finish
sem.ClearStatusLine(0)
if trackMag > 0:
    sem.RestoreLowDoseParams("R")                                                               # restore record mag before script just in case
sem.TiltTo(0)
sem.SetDefocus(focus0)
sem.SetImageShift(0, 0)
sem.CloseFile()
updateTargets(runFileName, targets)

# Format final tilt stacks
# With trackInView the tracking series has no frames, so its .mrc is the only copy of that data - it must not be
# deleted on the strength of a frame check, and it is not something anyone reconstructs from either. It is left
# in place and reported instead.
trackIdx = 0 if trackInView else -1
if delFinalStack:
    for pos, target in enumerate(targets):
        if pos == trackIdx:
            log(f"NOTE: {target['tsfile']} is the tracking series, which is kept even with delFinalStack (it has no frames to regenerate it from).")
            continue
        if checkFrames(target["tsfile"]):
            os.remove(target["tsfile"])
            log(f"NOTE: {target['tsfile']} was deleted. Please use saved frames to generate the tilt series.")
else:
    if sortByTilt or binFinalStack > 1:
        for target in targets:
            if sortByTilt:
                sortTS(target["tsfile"])
            if binFinalStack > 1:
                binStack(target["tsfile"], binFinalStack)

### Energy filter ZLP refinement between target groups
checkSlitZLP()

totalTime = round(sem.ReportClock() / 60, 1)
perTime = round(totalTime / len(position), 1)
if recoverInput == 1:
    perTime = f"since recovery: {perTime}"
log(datetime.now().strftime("%d.%m.%Y %H:%M:%S"))
log(f"##### All tilt series completed in {totalTime} min ({perTime} min per tilt series) #####", color=3, style=1)
saveLog()

sem.Exit()
