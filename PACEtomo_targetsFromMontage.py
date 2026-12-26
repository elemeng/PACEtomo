#!Python
# ===================================================================
#ScriptName     PACEtomo_targetsFromMontage
# Author:       Fabian Eisenstein
# Created:      2022/12/09
# Revision:     v1.26
# Last Change:  2026/11/26: in liveReferences mode, the re-alignment is now done inside the script with
#               RealignToNavItem on the current item (moves the stage incl. Z and aligns to the map, ending with zero
#               image shift), instead of relying on an external Acquire at Items pass to re-align first. The previous
#               MoveStageTo to the point's stored stage coordinates is gone, so the re-aligned position is kept; the
#               FindOffsetInImage loop only nudges the residual offset, and only the View image is used to re-align
#               (the Preview is taken once re-alignment is done, as before).
#               2026/10/29: the script is now started directly (one Run) and prepares ALL groups whose first point carries
#               the Acquire ("A") flag in the Navigator: mark the leader (the tracking target, i.e. the top point) of
#               every group you want to prepare with A, run the script once, and it produces one <name>_tgts.txt and one
#               set of reference maps per marked group. When all groups are done, the A flags of the points it processed
#               are cleared, so the same group is not prepared a second time. The A flag that is put on target 1's map of
#               every prepared group stays, because that is what a following Acquire at Items pass acquires at.
#               (Acquire at Items is no longer the way to run this script: it ran the script once per marked point and
#               every run prepared the whole group again.) If no group leader is marked, the script stops and says so.
#               2026/10/16: fixed the reason why the Navigator items of this script could not be read back: MapBinning
#               was written as "2.0" where SerialEM requires an integer (the binning comes back as a float from
#               ImageProperties and is multiplied by the binFactor for Gatan cameras), so the reader reported every
#               item of the run as "gave an error getting the data" and the reference maps could not be used. Both the
#               value itself and the writer (NavValue) now emit whole numbers without a decimal point, which also
#               repairs Navigator files written by earlier versions.
#               2026/10/15: the new Navigator items are now added by writing them to a separate file and merging it
#               (MergeNavFile), instead of rewriting the whole Navigator file and reading it back in. A read of the
#               whole file fails when ANY of its items refers to a map file that cannot be found or opened, which kept
#               the reference maps of the run out of the Navigator; the merge reads only the new items. If the merge
#               fails, the files written by the script are read back once with OpenOldFile + ReadFile to tell whether
#               they are the problem. WriteNav no longer consumes the item labels, so the same items can be written to
#               the merge file and, if needed, to the whole file in the fallback.
#               2026/10/15: every message is now also written to PACEtomo_targetsFromMontage.log in the current
#               directory (the log window cannot be copied on the microscope), the log starts with the path and the
#               modification time of the file that is actually running and with the mode (liveReferences or cropping),
#               because the script is edited here but run from a copy on the microscope PC, and each point now says
#               whether it takes live images or crops.
#               2026/10/15: added the liveReferences mode: a real View and Preview image are taken at every point and
#               used as its references, which removes the resampling and the padding of the virtual maps and gives the
#               references the resolution of the live images. Before each pair of reference images the target is
#               re-aligned to the position of the point in the map with the image shift (FindOffsetInImage locates the
#               map content around the point in the live View image; OffsetToStage converts the offset with SerialEM's
#               image to stage transformation and ImageShiftByStageDiff applies it), because the position of a point
#               taken from the map is not accurate enough and the target has to sit in the centre of its references -
#               that is what PACEtomo aligns the acquired images to. The correction inverts itself if it does not
#               improve the position, and the offsets before/after are logged.
#               2026/10/15: points of a group are now cropped from the map they were actually added on. SerialEM
#               reports the image coordinates of a group only for the map that is loaded, so a group whose points
#               were added on several maps (e.g. on sections 2,3,4 of a multi-section view map) could not be
#               cropped: the previous version either aborted, or (before the abort was added) dropped those points
#               and cropped the following targets at the wrong place. The maps each point was added on are now
#               taken from the Navigator file, each map is loaded when needed and the coordinates are queried per
#               item (ReportItemImageCoords); the result is validated against the group coordinates, so a
#               disagreement falls back to the old behaviour. Also added the version and progress lines in the log.
#               2026/10/15: the targets file is now written BEFORE the Navigator is updated, and updating the Navigator
#               is no longer fatal: SerialEM refuses to read a Navigator file when any of its items refers to a map file
#               that cannot be found or opened (reported as "N items could not be read in from Navigator file ... gave an
#               error getting the data"), which used to abort the script after the maps had already been made and left no
#               targets file; added a check that all points of the group are on the map that gets loaded, since
#               GetNavGroupImageCoords only returns the points inside that image (points added on other maps, e.g. on
#               sections 2/3/4 of a multi-section View map, were silently dropped and mis-placed the crops or crashed
#               with an IndexError)
#               2026/09/18: virtual maps are cropped to EXACTLY the dimensions and pixel size of the real low-dose View and
#               Record template images (previously the template pixel size was divided by the binning again and the crop was
#               sized from the camera properties, so the maps had a wrong scale and did not match live images; e.g. K3 bin 8
#               gave 720x511 at the wrong pixel size vs 720x508 live, which made SerialEM's alignment/map matching fail or stall)
#               2026/01/31: added onlyView mode to skip generation of Preview maps
#               2024/05/14: added warning for items not on map, added proper check for camera type

# Take a montage of your target area. 
# Select targets using the navigator with "Add Points" (points have to be part of the same group).
# Drag the tracking target position to the top of the group.
# Mark the first (top) point of every group you want to prepare with the Acquire flag ("A" in the Navigator) and run the
# script once (select any point and press Run). The script prepares EVERY group whose first point is marked, one
# <name>_tgts.txt and one set of reference maps per group, and then clears the A flags of the points it used.
# (Make sure drawing of points is not disabled in Navigator.)
# You can run the script in the DUMMY version. Just ignore the error messages. It does need a "template" map for Record and View mode in that case. These should have the Navigator Notes "Template Preview" and "Template View", respectively.

##### SETTINGS #####

onlyView = True # set to True to only create View maps and not Preview maps and targets file
noUI    = True     # set to True to skip the folder selection dialog at the start of the run (the files go into SerialEM's
                    # current directory). The rootname is always prefix plus the number of the group, no dialog is shown.
prefix  = "20261226_msperm_wt_htf"     # rootname for all groups of the run; group N gets prefix_NN (e.g. CATIP-KO_HTF_01), so
                    # every group writes its own prefix_NN_tgts.txt and prefix_NN_tgt_*.mrc files
clearAcquireWhenDone = True # clear every Acquire (A) flag when the run is done, so that the next run does not prepare the
                    # same groups again. Set to False to leave the flags as they were.
markTarget1ForAcquisition = True    # put the Acquire ("A") flag on the map of target 1 of every prepared group. That map
                    # carries the group's targets file name in its Note, so this is the item that starts the acquisition
                    # of the group (select it in the Navigator and press Run, or use Acquire at Items). The A flags of the
                    # input points are cleared afterwards, and this flag is added to the NEW items after that, so it
                    # survives the cleanup.
liveReferences = False # True: take a real View and Preview image at every point and use them as the references of
                    # that target (like PACEtomo_selectTargets), re-aligning to the point in the map first. The
                    # references then contain the resolution of the live images instead of the map, at the cost of one
                    # View and one Preview exposure per point. False: crop the references out of the montage map.
refAlignTol = 0.05  # target position tolerance [microns] of the re-alignment in the liveReferences mode; the target is
                    # re-aligned with the image shift until it is centred within this distance

### END SETTINGS ###

import serialem as sem
import os
import re
import shutil
import time
import copy
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.image as mpimg
import mrcfile
from skimage.transform import resize

### FUNCTIONS ###

def WriteTargets(targetFile, targets, savedRun=False, resume={"sec": 0, "pos": 0}, settings={}):
    output = ""
    if settings != {}:
        for key, val in settings.items():
            if val != "":
                output += "_set " + key + " = " + str(val) + "\n"
        output += "\n"
    if resume["sec"] > 0 or resume["pos"] > 0:
        output += "_spos = " + str(resume["sec"]) + "," + str(resume["pos"]) + "\n" * 2
    for pos in range(len(targets)):
        output += "_tgt = " + str(pos + 1).zfill(3) + "\n"
        for key in targets[pos].keys():
            output += key + " = " + str(targets[pos][key]) + "\n"
        if savedRun:
            output += "_pbr" + "\n"
            for key in savedRun[pos][0].keys():
                output += key + " = " + str(savedRun[pos][0][key]) + "\n"
            output += "_nbr" + "\n"
            for key in savedRun[pos][1].keys():
                output += key + " = " + str(savedRun[pos][1][key]) + "\n"
        output += "\n"
    with open(targetFile, "w") as f:
        f.write(output)
    return output

def LogTargets(targets):
    # Write the targets of one group to the log as they are stored in its targets file, so that the result of a group is
    # visible as soon as that group is done instead of only in a summary at the end of the run.
    for pos in range(len(targets)):
        WriteLog("    _tgt = " + str(pos + 1).zfill(3))
        for key in targets[pos].keys():
            WriteLog("    " + key + " = " + str(targets[pos][key]))
    WriteLog("")

def WriteMrc(outfilename, image, pixSize):
    with mrcfile.new(os.path.join(curDir, outfilename), overwrite=True) as mrc:
        mrc.set_data(image)
        mrc.voxel_size = (pixSize, pixSize, pixSize)
        mrc.update_header_from_data()
        mrc.update_header_stats()

def ParseNav(navFile):
    with open(navFile) as f:
        navContent = f.readlines()
    header = []
    items = []
    newItem = {}
    index = 0

    for line in navContent:
        col = line.rstrip().split(" ")
        if col[0] == "": 
            if "Item" in newItem.keys():
                items.append(newItem)
                newItem = {}
                continue
            else:
                continue
        if line.startswith("[Item"):
            index += 1
            newItem = {"index": index, "Item": col[2].strip("]")}
        elif "Item" in newItem.keys():
            newItem[col[0]] = [val for val in col[2:]]
        else:
            header.append(line)
    if "Item" in newItem.keys():    #append last target
        items.append(newItem)
    return header, items

def NavValue(val):
    # Values of some keys have to be integers (e.g. MapBinning, MapMagInd, MapSection): SerialEM reports the whole item
    # as unreadable ("items could not be read in from Navigator file ... gave an error getting the data") when such a
    # key holds "2.0" instead of "2", and then every item of that run is lost. A number that is a whole number is
    # therefore always written without a decimal point, whether it is a number or a string read from a file, which also
    # repairs files written by earlier versions of this script.
    if isinstance(val, (float, np.floating)) and float(val) == int(val):
        return str(int(val))
    if isinstance(val, str) and "." in val:
        try:
            if float(val) == int(float(val)):
                return str(int(float(val)))
        except ValueError:
            pass
    return str(val)

def WriteNav(header, items, filename):
    # the items are written to a separate Navigator file, either to be merged into the Navigator or to be read back in
    # as the whole file, so the labels and indices of the items are not consumed here
    text = ""
    for line in header:
        text += line
    text += os.linesep
    for navItem in items:
        item = dict(navItem)
        text += "[Item = " + item["Item"] + "]" + os.linesep
        item.pop("Item")
        item.pop("index")
        for key, attr in item.items():
            text += key + " = "
            for val in attr:
                text += NavValue(val) + " "
            text += os.linesep
        text += os.linesep
    with open(filename, "w", newline="") as f:
        f.write(text)
    return

def CropImage(image, coords, fov):
    imageCrop = image[max(0, int(coords[0] - fov[0] / 2)):min(image.shape[0], int(coords[0] + fov[0] / 2)), max(0, int(coords[1] - fov[1] / 2)):min(image.shape[1], int(coords[1] + fov[1] / 2))]
    if imageCrop.shape != fov:
        mean = np.mean(imageCrop)
        if imageCrop.shape[0] < fov[0]:
            padding = np.full((int(fov[0] - imageCrop.shape[0]), imageCrop.shape[1]), mean)
            if int(coords[0] - fov[0] / 2) < 0:
                imageCrop = np.concatenate((padding, imageCrop), axis=0)
            if int(coords[0] + fov[0] / 2) > image.shape[0]:
                imageCrop = np.concatenate((imageCrop, padding), axis=0)
        if imageCrop.shape[1] < fov[1]:
            padding = np.full((imageCrop.shape[0], int(fov[1] - imageCrop.shape[1])), mean)
            if int(coords[1] - fov[1] / 2) < 0:
                imageCrop = np.concatenate((padding, imageCrop), axis=1)
            if int(coords[1] + fov[1] / 2) > image.shape[1]:
                imageCrop = np.concatenate((imageCrop, padding), axis=1)
        WriteLog("WARNING: Target position is close to the edge of the map and was padded.")
    return imageCrop

def FovInSourcePixels(sizeX, sizeY, pixSize, srcPixSize):
    # area covered by an image of sizeX x sizeY at pixel size pixSize, in pixels of an image with pixel size srcPixSize
    return int(sizeY * pixSize / srcPixSize), int(sizeX * pixSize / srcPixSize)

def CropFits(image, coords, fov):
    # whether a crop of size fov (y, x) centred on coords (y, x) lies completely inside the image
    return (coords[0] - fov[0] / 2 >= 0 and coords[0] + fov[0] / 2 <= image.shape[0] and
            coords[1] - fov[1] / 2 >= 0 and coords[1] + fov[1] / 2 <= image.shape[1])

def CropWithMask(image, coords, fov):
    # crop of size fov (y, x) centred on coords (y, x) without padding, and a mask of the pixels covered by the image
    y0, x0 = int(coords[0] - fov[0] / 2), int(coords[1] - fov[1] / 2)
    crop = np.zeros(fov, dtype=float)
    mask = np.zeros(fov, dtype=bool)
    yStart, yEnd = max(0, y0), min(image.shape[0], y0 + fov[0])
    xStart, xEnd = max(0, x0), min(image.shape[1], x0 + fov[1])
    if yEnd > yStart and xEnd > xStart:
        crop[yStart - y0:yEnd - y0, xStart - x0:xEnd - x0] = image[yStart:yEnd, xStart:xEnd]
        mask[yStart - y0:yEnd - y0, xStart - x0:xEnd - x0] = True
    return crop, mask

def CorrelationAtShift(a, b, shift):
    # normalised correlation coefficient of a and b when b is shifted by shift, used as quality measure of a match
    shifted = np.roll(np.roll(b, int(round(shift[0])), axis=0), int(round(shift[1])), axis=1)
    norm = np.sqrt(np.sum(a * a) * np.sum(shifted * shifted))
    return float(np.sum(a * shifted) / norm) if norm > 0 else 0.0

def FindOffsetInImage(mapImage, mapCoords, mapPixSize, image, pixSize):
    # Locate the content at mapCoords of mapImage in image by cross-correlation and return its offset (dy, dx) from the
    # centre of image in pixels of image. Also returns the match quality (normalised correlation coefficient at that
    # offset) and how much the best peak stands out from the next one. Returns dy = dx = None if too little of the new
    # image is covered by the map or the match is not reliable. Both images must have the same orientation (same camera
    # and the same rotation of the magnification).
    fov = FovInSourcePixels(image.shape[1], image.shape[0], pixSize, mapPixSize)
    patch, mask = CropWithMask(mapImage, mapCoords, fov)
    if mask.sum() < 0.25 * mask.size:
        return None, None, 0.0, 0.0
    patch = np.where(mask, patch, patch[mask].mean())
    patch = resize(patch, image.shape, preserve_range=True, anti_aliasing=True)
    maskImage = resize(mask.astype(float), image.shape, order=0, preserve_range=True) > 0.5
    if maskImage.sum() < 0.25 * maskImage.size:
        return None, None, 0.0, 0.0
    a = patch - patch[maskImage].mean()
    b = image - image[maskImage].mean()
    a[~maskImage] = 0.0
    b[~maskImage] = 0.0
    corr = np.fft.ifft2(np.fft.fft2(a) * np.conj(np.fft.fft2(b))).real
    peak = np.array(np.unravel_index(np.argmax(corr), corr.shape), dtype=float)
    shift = np.where(peak > np.array(corr.shape) / 2, peak - np.array(corr.shape), peak)
    quality = CorrelationAtShift(a, b, shift)
    # The best peak has to stand out from the next one, because a periodic specimen (holes, grid bars) gives several
    # similar peaks and the offset would be ambiguous. The offset also has to be small enough for the target to be
    # inside the image at all.
    nextPeaks = corr.copy()
    row, col = int(peak[0]) % corr.shape[0], int(peak[1]) % corr.shape[1]
    nextPeaks[max(0, row - 5):row + 6, max(0, col - 5):col + 6] = -np.inf
    nextPeak = float(nextPeaks.max())
    sharpness = float(corr.max() / nextPeak) if nextPeak > 0 else float("inf")
    dy, dx = -shift[0], -shift[1]                         # offset of the content from the centre of image
    if (quality < 0.25 or sharpness < 2.0 or abs(dy) > 0.45 * image.shape[0] or abs(dx) > 0.45 * image.shape[1]):
        return None, None, quality, sharpness
    return dy, dx, quality, sharpness

def MapIndexFromMapID(navItems):
    # Table index of every MAP of the Navigator, keyed by its MapID: {MapID: 1-based table index}.
    # The DrawnID key of a point holds the MapID of the map the point was drawn on, NOT a table index, so the map to load
    # has to be looked up here (LoadOtherMap and the group commands take a table index). Points have a MapID of their own,
    # so they are left out: only items that are not points are maps.
    indexOf = {}
    for index, item in enumerate(navItems, start=1):
        if "MapID" in item and not IsPoint(item):
            indexOf[int(item["MapID"][0])] = index
    return indexOf

def GroupItemsFromNav(navItems, groupID, stageX, stageY):
    # Points of a group and the map each of them was added on, from a parsed Navigator file, in table order.
    # Returns (points, maps) with points = [(table index, item), ...] and maps = {map ID: table index}; or
    # (None, None) if the points in the file do not agree with the stage coordinates SerialEM reports for the group
    # (then the file cannot be used to tell which point belongs to which map).
    points = []
    for index, item in enumerate(navItems, start=1):
        if "GroupID" not in item or int(item["GroupID"][0]) != groupID:
            continue
        # A point carries its own MapID as well (a unique ID like every Navigator item), so the item type decides what is
        # a point, not the presence of MapID - checking MapID dropped every real point.
        if not IsPoint(item) or "DrawnID" not in item or "StageXYZ" not in item:
            continue                       # maps and items without a drawn-on map are not targets
        points.append((index, item))
    if len(points) != stageX.size or len(points) != stageY.size:
        return None, None
    for (index, item), x, y in zip(points, stageX, stageY):
        if abs(float(item["StageXYZ"][0]) - x) > 0.02 or abs(float(item["StageXYZ"][1]) - y) > 0.02:
            return None, None              # the order or the positions do not agree
    maps = {}
    for index, item in enumerate(navItems, start=1):
        if "MapID" in item:
            maps[int(item["MapID"][0])] = index
    return points, maps

def PointImageCoords(itemIndex, buf):
    # Pixel coordinates (y, x) of a Navigator item on the image in the buffer, or None if they cannot be obtained.
    # This works for any map, so a point can be placed on the map it was added on even if another map is loaded.
    try:
        coords = sem.ReportItemImageCoords(itemIndex, buf)
    except Exception:
        return None
    if not isinstance(coords, (list, tuple)) or len(coords) < 2:
        return None
    try:
        return float(coords[1]), float(coords[0])       # the command reports X and Y; images are indexed (y, x)
    except (TypeError, ValueError):
        return None

def OffsetToStage(dy, dx, buf):
    # Stage shift [microns] that moves the image content by (dy, dx) pixels, using SerialEM's image to stage
    # transformation for the image in the buffer (image coordinates have Y from the top, as in SerialEM's commands).
    try:
        matrix = sem.BufImageToStageMatrix(buf, 1)
    except Exception:
        return None, None
    if not isinstance(matrix, (list, tuple)) or len(matrix) < 4:
        return None, None
    try:
        xPerX, xPerY, yPerX, yPerY = [float(value) for value in matrix[:4]]
        return dx * xPerX + dy * xPerY, dx * yPerX + dy * yPerY
    except (TypeError, ValueError):
        return None, None

### END FUNCTIONS ###

### LOG ###

# Every message of this script is echoed to the SerialEM log window and written to a log file, so that a failure can
# be reported without copying the log window. The file is created in the current directory of SerialEM (change it with
# UserSetDirectory at the start of a run if you want it somewhere else).

logPath = None
logBuffer = []
try:
    logPath = os.path.join(sem.ReportDirectory(), "PACEtomo_targetsFromMontage.log")
    open(logPath, "w").close()
except Exception:
    logPath = None

def WriteLog(text):
    sem.Echo(text)
    if logPath is None:
        logBuffer.append(text)
        return
    try:
        with open(logPath, "a") as logHandle:
            logHandle.write(text + os.linesep)
    except Exception:
        pass

### SETTINGS DONE ###

s2ssMatrix = None
dummy = False
try:
    WriteLog("NOTE: Script file: " + os.path.abspath(__file__) + " (last modified " + time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(__file__))) + ")")
except Exception:
    WriteLog("NOTE: Script file: unknown (the script was pasted into the script window or __file__ is not available).")
if logPath is None:
    WriteLog("WARNING: No log file could be created in the current directory; the messages below are only in the log window.")
else:
    WriteLog("NOTE: Writing a log of this run to " + logPath)

if sem.ReportProperty("DummyInstance") == 1:
    if not onlyView:
        WriteLog("WARNING: You are using SerialEM in DUMMY mode. Make sure a View image and Preview image template are available in the Navigator!")
    else:
        WriteLog("WARNING: You are using SerialEM in DUMMY mode. Make sure a View image template is available in the Navigator!")
    dummy = True

if onlyView:
    WriteLog("NOTE: Running in View-only mode: Only View maps will be created. Please change the setting in the script if you want to create Preview maps as well.")

WriteLog("NOTE: PACEtomo_targetsFromMontage, Revision v1.16 (2026/10/29). If this line does not show the version you expect, the script that ran is not this file.")

# Output directory (chosen once for all groups of this run)

if not noUI:
    sem.UserSetDirectory("Please choose a directory for saving targets and tilt series!")

curDir = sem.ReportDirectory()

if logPath is None:                 # no log file could be created before the user chose a directory
    try:
        logPath = os.path.join(curDir, "PACEtomo_targetsFromMontage.log")
        open(logPath, "w").close()
        for logLine in logBuffer:
            with open(logPath, "a") as logHandle:
                logHandle.write(logLine + os.linesep)
        logBuffer = []
        WriteLog("NOTE: Writing a log of this run to " + logPath)
    except Exception:
        logPath = None

# Make sure nav contains template images

prevID = int(sem.NavIndexWithNote("Template Preview"))
viewID = int(sem.NavIndexWithNote("Template View"))
if (prevID == 0 and not onlyView) or viewID == 0:
    if not dummy:
        sem.SetColumnOrGunValve(0)
        sem.AllowFileOverwrite(1)
        if prevID == 0 and not onlyView:
            sem.OpenNewFile("template_preview.mrc")
            sem.L()
            sem.S()
            prevID = int(sem.NewMap(0, "Template Preview"))
            sem.ChangeItemLabel(prevID, "TP")
            sem.CloseFile()
            if s2ssMatrix is None:
                s2ssMatrix = np.array(sem.StageToSpecimenMatrix(0)).reshape((2, 2))
        if viewID == 0:
            sem.OpenNewFile("template_view.mrc")
            sem.V()
            sem.S()
            viewID = int(sem.NewMap(0, "Template View"))
            sem.ChangeItemLabel(viewID, "TV")
            sem.CloseFile()
        sem.SetColumnOrGunValve(1)
        sem.AllowFileOverwrite(0)
    else:
        sem.OKBox("ERROR: Template for View or Preview image was not found!")
        WriteLog("ERROR: Template for View or Preview image was not found!")
        WriteLog("If you have a View and Preview image in the Navigator that you want to use as template, please change the Navigator Note to 'Template View' and 'Template Preview', respectively.")
        sem.Exit()

# Read the Navigator file

# The file says which points belong to which group, which of them carry the Acquire ("A") flag and which map each point
# was added on. It is read once here, because a single run prepares several groups.
#
# This happens AFTER the templates above have been made: a template made by the block above is a new Navigator item, and
# the file has to contain it before its index is used. The previous version read the file first, so a run that had to
# create the templates crashed later with "IndexError: list index out of range" when it copied the template item (the
# log showed "No item has note Template View" followed by the templates being created).

sem.SaveNavigator()
try:
    navFile = sem.ReportNavFile()
except Exception as e:
    WriteLog("ERROR: There is no Navigator file defined (" + str(e) + ").")
    WriteLog("ERROR: Save the Navigator with Navigator - Save as / Save before running this script; without a file the groups and their points cannot be read.")
    sem.Exit()
try:
    navFile = navFile[0] if isinstance(navFile, (list, tuple)) else navFile
    navFile = str(navFile)
except Exception:
    pass
navHeader, navItems = ParseNav(navFile)
WriteLog("NOTE: Navigator file: " + navFile + " (" + str(len(navItems)) + " items)")

# Locate the template items in the parsed file by their Note, not by the index SerialEM returned: that index is a table
# position, and the file has to contain that many items for it to be usable at all.

def TemplateItemIndex(items, note):
    for index, item in enumerate(items, start=1):
        if "Note" in item and len(item["Note"]) > 0 and " ".join(item["Note"]) == note:
            return index
    return 0

viewID = TemplateItemIndex(navItems, "Template View")
prevID = TemplateItemIndex(navItems, "Template Preview") if not onlyView else 0
if viewID == 0 or (not onlyView and prevID == 0):
    WriteLog("ERROR: The template images (Template View" + ("" if onlyView else ", Template Preview") + ") are not in the Navigator file " + navFile + " (" + str(len(navItems)) + " items).")
    WriteLog("ERROR: They were just created; save the Navigator and run the script again so that the new items can be used.")
    sem.Exit()
WriteLog("NOTE: Template View is item " + str(viewID) + ("" if onlyView else ", Template Preview is item " + str(prevID)) + " in the Navigator file.")

# Load templates: the virtual maps are cropped to EXACTLY the dimensions and pixel size of the real
# low-dose View and Record images saved as templates, so that they are indistinguishable from a live
# acquisition for SerialEM's alignment and map matching.

sem.LoadOtherMap(viewID, "A")
imgProp = sem.ImageProperties("A")
viewPixSize = imgProp[4] * 10                                                           # pixel size as stored (do NOT divide by binning)
viewSizeX, viewSizeY = imgProp[0], imgProp[1]                                           # exact template image dimensions
viewBinning = imgProp[2]                                                                # binning of the template image

if not onlyView:
    sem.LoadOtherMap(prevID, "A")
    imgProp = sem.ImageProperties("A")
    recordPixSize = imgProp[4] * 10
    recordSizeX, recordSizeY = imgProp[0], imgProp[1]
    recordBinning = imgProp[2]

    if recordPixSize == viewPixSize:
        sem.OKBox("ERROR: Template for View or Preview show the same pixel size! Make sure the maps could be loaded properly!")
        WriteLog("ERROR: Template for View or Preview show the same pixel size! Make sure the maps could be loaded properly!")
        sem.Exit()

if sem.ReportCameraProperty(0, "K2Type") > 0:
    binFactor = 2           # gatan cameras need the extra binning factor because SR is bin 1 
else:
    binFactor = 1

# Make sure s2s matrix is defined

if not dummy and s2ssMatrix is None:
    sem.GoToLowDoseArea("R")
    s2ssMatrix = np.array(sem.StageToSpecimenMatrix(0)).reshape((2, 2))

# Which groups have to be prepared?

# The leader (first point) of a group has to carry the Acquire flag: the tracking target is the first point of a group,
# and marking it is how a group is selected for this run. A group is prepared once, no matter how many of its points are
# marked.

def UniqueRootName(curDir, userName, usedNames):
    # A rootname whose targets file does not exist yet and that was not handed out already in this run. A name that is
    # taken is advanced by one at its trailing number (prefix_01 -> prefix_02) instead of being appended to
    # (prefix_01 -> prefix_012), so the names of the groups stay a clean series whether or not the file was left behind by
    # an earlier run.
    match = re.match(r"^(.*?)(\d+)$", userName)
    if match:
        stem, width = match.group(1), len(match.group(2))
        number = int(match.group(2))
    else:
        stem, width, number = userName + "_", 2, 0
    candidate = userName
    while candidate in usedNames or os.path.exists(os.path.join(curDir, candidate + "_tgts.txt")):
        number += 1
        candidate = stem + str(number).zfill(width)
    if candidate != userName:
        WriteLog("NOTE: The rootname " + userName + " is already in use; the name " + candidate + " is used instead.")
    usedNames.append(candidate)
    return candidate

def DescribeError(e):
    # Text of an exception for the log. SerialEM raises errors that can have an empty message, which left the previous
    # version logging "ERROR: ... could not be prepared: " with nothing after it, so the type is added in that case.
    text = str(e).strip()
    if text == "":
        return type(e).__name__ + " (no message; SerialEM reports it on the log line just before)"
    return text

def ItemAcquireFlag(item):
    # Whether a Navigator item carries the Acquire ("A") flag, which SerialEM writes as the key "Acquire = 1".
    return "Acquire" in item and len(item["Acquire"]) > 0 and item["Acquire"][0].strip() not in ("0", "", "-1")

def ItemStage(item):
    # stage coordinates of a Navigator item as text, for the log; "?" if the item has none
    if "StageXYZ" in item and len(item["StageXYZ"]) >= 2:
        return item["StageXYZ"][0] + ", " + item["StageXYZ"][1]
    return "?"

def IsPoint(item):
    # Whether a Navigator item is a point. SerialEM writes Type 0 for a point, 1 for a drawn item (polygon, line) and 2 for
    # a map. A point has its own MapID like every item, so MapID cannot be used to tell a map from a point; when the Type
    # key is missing, DrawnID (only points are drawn on a map) separates a point from a map.
    if "Type" in item and len(item["Type"]) > 0:
        return item["Type"][0].strip() == "0"
    return "DrawnID" in item and "StageXYZ" in item

def GroupInfo(navItems):
    # Groups of the Navigator in table order, with the first POINT of each group as its leader. A group can contain items
    # that are not points (a map made in the group, a polygon), so the leader is the first item that is a point - that is
    # the tracking target, which is kept at the top of the group.
    # Returns (order, groups) with groups[groupID] = {"leader": index or None, "item": item or None, "members": [indices]}.
    groups = {}
    order = []
    for index, item in enumerate(navItems, start=1):
        if "GroupID" not in item:
            continue
        groupID = int(item["GroupID"][0])
        if groupID == 0:
            continue                      # 0 means: not in a group
        if groupID not in groups:
            groups[groupID] = {"leader": None, "item": None, "members": []}
            order.append(groupID)
        groups[groupID]["members"].append(index)
        if groups[groupID]["leader"] is None and IsPoint(item):
            groups[groupID]["leader"] = index
            groups[groupID]["item"] = item
    return order, groups

groupOrder, groups = GroupInfo(navItems)
mapIndexOfID = MapIndexFromMapID(navItems)
markedGroups = []
skippedGroups = []
for groupID in groupOrder:
    group = groups[groupID]
    markedMembers = [index for index in group["members"] if ItemAcquireFlag(navItems[index - 1])]
    if len(markedMembers) == 0:
        continue                            # not marked at all: simply not part of this run
    if group["leader"] is None:
        WriteLog("WARNING: Group " + str(groupID) + " is not prepared: it contains no point (only maps/drawn items), so there is no first point to prepare it from.")
        skippedGroups.append(groupID)
        continue
    leader = group["item"]
    if not ItemAcquireFlag(leader):
        WriteLog("WARNING: Group " + str(groupID) + " is not prepared: only its point(s) " + ", ".join([str(i) for i in markedMembers]) + " are marked, but a group is prepared from its FIRST point (Navigator item " + str(group["leader"]) + ", the tracking target).")
        skippedGroups.append(groupID)
        continue
    # DrawnID holds the MapID of the map the point was added on (the same number appears as MapID of another item), so it
    # has to be resolved to that map's table index. Passing the MapID on as an index made every group fail in LoadOtherMap.
    drawnMapID = int(leader.get("DrawnID", ["0"])[0])
    if drawnMapID == 0:
        WriteLog("ERROR: The first point of group " + str(groupID) + " was not added on a map, so the group cannot be prepared. Save a map and add the points on it.")
        skippedGroups.append(groupID)
        continue
    if drawnMapID not in mapIndexOfID:
        WriteLog("ERROR: Group " + str(groupID) + " is not prepared: the map its first point was added on (MapID " + str(drawnMapID) + ") is not in the Navigator file. Save the Navigator and try again.")
        skippedGroups.append(groupID)
        continue
    markedGroups.append((groupID, group["leader"], leader, drawnMapID, mapIndexOfID[drawnMapID]))

WriteLog("NOTE: " + str(len(groupOrder)) + " group(s) in the Navigator, " + str(len(markedGroups)) + " with a marked first point.")

if len(markedGroups) == 0:
    WriteLog("ERROR: No group is marked for preparation: put the Acquire (A) flag on the FIRST point (the tracking target, i.e. the top point) of every group you want to prepare, then run the script again.")
    if sem.ReportIfNavAcquiring()[0]:
        sem.SkipAcquiringNavItem()          # do not use up the item of an Acquire at Items pass
        sem.EndAcquireAtItems()
    sem.Exit()

# Prepare one group: reference images of every point and the target parameters

def PrepareGroup(groupID, drawnMapID, drawnIndex, navItems, curDir, userName, usedNames):
    # Everything happens in local variables, so a group that cannot be prepared can be reported and the next one still
    # processed. Raises RuntimeError for the conditions that make a group impossible (the caller reports and continues).
    # drawnMapID is the MapID of the map the group was added on, drawnIndex its table index (what LoadOtherMap expects).

    # Load the map the points of this group were added on

    sem.LoadOtherMap(drawnIndex, "A")

    buffer, *_ = sem.ReportCurrentBuffer()

    imgProp = sem.ImageProperties(buffer)
    x = imgProp[0]
    y = imgProp[1]
    pixSize = imgProp[4] * 10

    image = np.asarray(sem.bufferImage(buffer), dtype=float)

    # Get point coords

    sem.GetNavGroupStageCoords(groupID, "groupStageX", "groupStageY", "groupStageZ")

    groupStageX = np.array(sem.GetVariable("groupStageX").split(), dtype=float)
    groupStageY = np.array(sem.GetVariable("groupStageY").split(), dtype=float)
    stageZ = np.array(sem.GetVariable("groupStageZ").split(), dtype=float)[0]

    if groupStageX.size == 0:
        raise RuntimeError("SerialEM reports no points for this group.")

    # SerialEM places the group's points in the loaded map image and returns only the ones that lie within it, so a group
    # whose points were added on more than one map (e.g. on several sections of a multi-section view map) comes back short.

    try:
        sem.GetNavGroupImageCoords(groupID, buffer, "groupImageX", "groupImageY")
        groupImageX = np.array(sem.GetVariable("groupImageX").split(), dtype=float)
        groupImageY = np.array(sem.GetVariable("groupImageY").split(), dtype=float)
    except Exception:
        groupImageX = np.array([])
        groupImageY = np.array([])

    if groupImageX.size != groupStageX.size or groupImageY.size != groupStageY.size:
        raise RuntimeError("Only " + str(groupImageX.size) + " of the " + str(groupStageX.size) + " points of this group could be placed on the map that was loaded (MapID " + str(drawnMapID) + "). All points of a group have to be added on the same map, i.e. on the same section of the same file. Please add the targets of this group on one map, or split them into one group per map.")

    # Which map was each point of the group added on?

    groupPoints, mapItems = GroupItemsFromNav(navItems, groupID, groupStageX, groupStageY)
    if groupPoints is not None:
        pointMaps = []
        for _, pointItem in groupPoints:
            if int(pointItem["DrawnID"][0]) not in pointMaps:
                pointMaps.append(int(pointItem["DrawnID"][0]))
        WriteLog("NOTE: " + str(len(groupPoints)) + " point(s) in this group, added on " + str(len(pointMaps)) + " map(s).")

        # The points on the loaded map have to get exactly the coordinates that SerialEM reports for the group, otherwise
        # the per-item coordinates (used for the points on the other maps) cannot be trusted either.

        onLoadedMap = [(index, item) for index, item in groupPoints if int(item["DrawnID"][0]) == drawnMapID]
        if len(onLoadedMap) != groupImageX.size or len(onLoadedMap) == 0:
            WriteLog("WARNING: The points of this group that were added on the loaded map (" + str(len(onLoadedMap)) + ") do not match the points SerialEM placed on it (" + str(groupImageX.size) + ").")
            groupPoints = None
        else:
            for k, (index, _) in enumerate(onLoadedMap):
                coords = PointImageCoords(index, buffer)
                if coords is None or abs(coords[0] - groupImageY[k]) > 2 or abs(coords[1] - groupImageX[k]) > 2:
                    WriteLog("WARNING: The image coordinates that SerialEM reports for the group and for the individual items do not agree (point " + str(k + 1) + " of those on the loaded map).")
                    groupPoints = None
                    break

    if groupPoints is None:
        WriteLog("WARNING: Falling back to the coordinates that SerialEM reports for the whole group on the loaded map; points added on other maps would be placed wrongly.")
        if dummy and (groupImageX.size != groupStageX.size or groupImageY.size != groupStageY.size):
            WriteLog("WARNING: In DUMMY mode SerialEM cannot place the group's points on the map; they are all placed in the centre of the map, which is what the DUMMY version of the script needs.")
            groupImageX = np.full(groupStageX.size, x / 2)
            groupImageY = np.full(groupStageY.size, y / 2)
        elif groupImageX.size != groupStageX.size or groupImageY.size != groupStageY.size:
            raise RuntimeError("Only " + str(groupImageX.size) + " of the " + str(groupStageX.size) + " points of this group could be placed on the map that was loaded (MapID " + str(drawnMapID) + "). This happens when the points of a group were added on different maps (e.g. on sections 2,3,4 of a multi-section view map), when the Navigator file and SerialEM disagree, or in DUMMY mode.")

    # Make sure the names of this group are unique (before anything is written)

    userName = UniqueRootName(curDir, userName, usedNames)
    tgtsFilePath = os.path.join(curDir, userName + "_tgts.txt")

    WriteLog("NOTE: Targets file of this group: " + tgtsFilePath)

    # Calculate field of view
    # The virtual maps get EXACTLY the dimensions and pixel size of the template images: the source image is cropped
    # over the area that one template image covers and resized to the template's pixel dimensions.

    if not onlyView:
        out_recX, out_recY = recordSizeX, recordSizeY

    out_viewX, out_viewY = viewSizeX, viewSizeY

    # Take the reference images

    tgtImages = []
    viewImages = []
    targets = []
    alignSign = 1                # direction of the image shift correction, inverted if a correction does not improve
    stageBefore = None
    loadedMapID = drawnMapID          # the map loaded above is the one the group leader was added on
    for i in range(groupStageX.size):
        WriteLog("Creating virtual map of point " + str(i + 1) + "...")

        # Load the map this point was added on, if it is not the one already loaded, and get its position in it
        # (in the liveReferences mode it is also needed after an acquisition has used the buffer, so it is always reloaded)

        if groupPoints is not None:
            pointIndex, pointItem = groupPoints[i]
            pointMapID = int(pointItem["DrawnID"][0])
            if pointMapID in mapItems and (pointMapID != loadedMapID or (liveReferences and not dummy)):
                sem.LoadOtherMap(mapItems[pointMapID], buffer)
                pixSize = sem.ImageProperties(buffer)[4] * 10
                image = np.asarray(sem.bufferImage(buffer), dtype=float)
                loadedMapID = pointMapID
            pointY, pointX = image.shape[0] / 2, image.shape[1] / 2
            if pointMapID == loadedMapID:
                coords = PointImageCoords(pointIndex, buffer)
                if coords is None:
                    WriteLog("WARNING: The position of point " + str(i + 1) + " on its map could not be obtained; its reference images are centred on the position of the map.")
                else:
                    pointY, pointX = coords
            else:
                WriteLog("WARNING: Point " + str(i + 1) + " was added on map ID " + str(pointMapID) + ", which is not in the Navigator file; using the loaded map.")
        else:
            pointY, pointX = groupImageY[i], groupImageX[i]

        if liveReferences and not dummy:
            # Take a real View image at the point and re-align to the position of the point in the map with the image shift:
            # a position taken from the map is not accurate enough, and the target has to sit in the centre of the reference
            # images, because those are what PACEtomo aligns the acquired images to. The Preview image is taken with the same
            # shift and is re-aligned as well, since it is the finer of the two references. The offsets are logged.

            if stageBefore is None:
                stageBefore = sem.ReportStageXYZ()
            WriteLog("NOTE: Taking a live View and Preview image at point " + str(i + 1) + " and re-aligning to its position in the map.")
            # Re-align to the current Navigator item here, so the script does not depend on an external Acquire at Items
            # pass having re-aligned before it ran. RealignToNavItem acts on the item this script is run on; it moves the
            # stage (including Z) to the item's stored position and aligns an image to the map. #R = 0 leaves the
            # microscope in the aligned state instead of restoring it. The three reset values (#S #N #Z) are left to the
            # Navigator Align Setup dialog by passing -1, and #Z = 1 ends with zero image shift (the stage is moved to
            # compensate), so the target is centred by the stage and the image shift stays available for PACEtomo.
            sem.RealignToNavItem(0, 0, -1, -1, 1)
            viewRef, viewRefPix, viewOffset = None, None, None
            previewRef, previewRefPix, previewOffset = None, None, None
            shifted = False
            previousOffset = None
            for attempt in range(3):
                sem.V()
                attemptPix = sem.ImageProperties(buffer)[4] * 10
                attemptImage = np.asarray(sem.bufferImage(buffer), dtype=float)
                dy, dx, quality, sharpness = FindOffsetInImage(image, (pointY, pointX), pixSize, attemptImage, attemptPix)
                if dy is None:
                    WriteLog("WARNING: The target could not be located in the View image of point " + str(i + 1) + " (match quality " + str(round(quality, 2)) + ", peak ratio " + str(round(sharpness, 1)) + "); the reference images are taken at the requested position.")
                    if viewRef is None:
                        viewRef, viewRefPix = attemptImage, attemptPix
                    break
                offset = float(np.hypot(dy, dx)) * attemptPix / 1000
                WriteLog("NOTE: Point " + str(i + 1) + ", re-alignment attempt " + str(attempt + 1) + ": target is " + str(round(offset, 3)) + " um from the requested position (match quality " + str(round(quality, 2)) + ").")
                if viewOffset is None or offset < viewOffset:
                    viewRef, viewRefPix, viewOffset = attemptImage, attemptPix, offset
                if offset <= refAlignTol or attempt == 2:
                    break
                if previousOffset is not None and offset >= previousOffset:
                    alignSign = -alignSign
                    WriteLog("WARNING: The re-alignment of point " + str(i + 1) + " did not improve; inverting the direction of the image shift correction.")
                previousOffset = offset
                moveX, moveY = OffsetToStage(dy, dx, buffer)
                if moveX is None:
                    WriteLog("WARNING: The image shift needed to re-align point " + str(i + 1) + " could not be calculated (BufImageToStageMatrix); the reference images are taken at the requested position.")
                    break
                sem.ImageShiftByStageDiff(alignSign * moveX, alignSign * moveY)
                shifted = True

            if not onlyView:
                for attempt in range(2):
                    sem.L()
                    attemptPix = sem.ImageProperties(buffer)[4] * 10
                    attemptImage = np.asarray(sem.bufferImage(buffer), dtype=float)
                    dy, dx, quality, sharpness = FindOffsetInImage(image, (pointY, pointX), pixSize, attemptImage, attemptPix)
                    if dy is None:
                        WriteLog("WARNING: The target could not be located in the Preview image of point " + str(i + 1) + " (match quality " + str(round(quality, 2)) + "); the reference images are taken as they are.")
                        if previewRef is None:
                            previewRef, previewRefPix = attemptImage, attemptPix
                        break
                    offset = float(np.hypot(dy, dx)) * attemptPix / 1000
                    WriteLog("NOTE: Point " + str(i + 1) + ": target is " + str(round(offset, 3)) + " um from the centre of its Preview image (match quality " + str(round(quality, 2)) + ").")
                    if previewOffset is None or offset < previewOffset:
                        previewRef, previewRefPix, previewOffset = attemptImage, attemptPix, offset
                    if offset <= refAlignTol or attempt == 1:
                        break
                    moveX, moveY = OffsetToStage(dy, dx, buffer)
                    if moveX is None:
                        break
                    sem.ImageShiftByStageDiff(alignSign * moveX, alignSign * moveY)
                    shifted = True

            if shifted:
                sem.ResetImageShift()       # reset the image shift, moving the stage to compensate, so that the field stays put

            if viewRef is None:
                WriteLog("ERROR: No View image could be taken at point " + str(i + 1) + ".")
            else:
                viewImageProc = np.flip(viewRef, axis=0).astype(np.float32)
                viewImages.append(viewImageProc)
                WriteMrc(userName + "_tgt_" + str(i + 1).zfill(3) + "_view.mrc", viewImageProc, viewRefPix)
                if viewRef.shape != (viewSizeY, viewSizeX) or abs(viewRefPix - viewPixSize) > 0.01:
                    WriteLog("WARNING: The View image of point " + str(i + 1) + " is " + str(viewRef.shape[1]) + "x" + str(viewRef.shape[0]) + " at " + str(round(viewRefPix, 2)) + " A/px, but the View template has " + str(viewSizeX) + "x" + str(viewSizeY) + " at " + str(round(viewPixSize, 2)) + " A/px; check the low dose View settings.")
                if not onlyView and previewRef is not None:
                    tgtImageProc = np.flip(previewRef, axis=0).astype(np.float32)
                    tgtImages.append(tgtImageProc)
                    WriteMrc(userName + "_tgt_" + str(i + 1).zfill(3) + ".mrc", tgtImageProc, previewRefPix)
                    if previewRef.shape != (recordSizeY, recordSizeX) or abs(previewRefPix - recordPixSize) > 0.01:
                        WriteLog("WARNING: The Preview image of point " + str(i + 1) + " is " + str(previewRef.shape[1]) + "x" + str(previewRef.shape[0]) + " at " + str(round(previewRefPix, 2)) + " A/px, but the Preview template has " + str(recordSizeX) + "x" + str(recordSizeY) + " at " + str(round(recordPixSize, 2)) + " A/px; check the low dose Preview/Record settings.")
        else:
            fovView = FovInSourcePixels(viewSizeX, viewSizeY, viewPixSize, pixSize)
            fovRec = FovInSourcePixels(recordSizeX, recordSizeY, recordPixSize, pixSize) if not onlyView else None
            edgeTarget = not CropFits(image, (pointY, pointX), fovView) or (not onlyView and not CropFits(image, (pointY, pointX), fovRec))

            # A target too close to the edge of the map cannot be cropped without padding. Padding produces a flat area with
            # a hard edge, which biases the realignment during the collection, since PACEtomo aligns to these references.

            if edgeTarget:
                WriteLog("WARNING: Point " + str(i + 1) + " is too close to the edge of the map and its reference images are padded with artificial pixels which can bias the realignment.")

            if not onlyView:
                imageCrop = CropImage(image, (pointY, pointX), fovRec)
                imageProc = np.flip(resize(imageCrop, (out_recY, out_recX), preserve_range=True, anti_aliasing=True).astype(np.float32), axis=0)
                tgtImages.append(imageProc)
                WriteMrc(userName + "_tgt_" + str(i + 1).zfill(3) + ".mrc", tgtImages[i], recordPixSize)

            imageCrop = CropImage(image, (pointY, pointX), fovView)
            viewImageProc = np.flip(resize(imageCrop, (out_viewY, out_viewX), preserve_range=True, anti_aliasing=True).astype(np.float32), axis=0)
            viewImages.append(viewImageProc)
            WriteMrc(userName + "_tgt_" + str(i + 1).zfill(3) + "_view.mrc", viewImageProc, viewPixSize)

        if not dummy:
            SSX, SSY = s2ssMatrix @ np.array([groupStageX[i] - groupStageX[0], groupStageY[i] - groupStageY[0]])
            if SSX > 15 or SSY > 15:
                WriteLog("WARNING: Point " + str(i + 1) + " requires image shifts (" + str(round(SSX, 1)) + "|" + str(round(SSY, 1)) + ") beyond the default image shift limit (15)!")
            tgt_params = {"tsfile": userName + "_ts_" + str(i + 1).zfill(3) + ".mrc", 
                        "viewfile": userName + "_tgt_" + str(i + 1).zfill(3) + "_view.mrc", 
                        "SSX": SSX, 
                        "SSY": SSY, 
                        "stageX": groupStageX[i], 
                        "stageY": groupStageY[i], 
                        "skip": "False"}
        else:       # leave out SS coords and calculate from stage coords on the fly in PACEtomo.py
            tgt_params = {"tsfile": userName + "_ts_" + str(i + 1).zfill(3) + ".mrc", 
                        "viewfile": userName + "_tgt_" + str(i + 1).zfill(3) + "_view.mrc", 
                        "stageX": groupStageX[i], 
                        "stageY": groupStageY[i], 
                        "skip": "False"}
        if not onlyView:
            tgt_params["tgtfile"] = userName + "_tgt_" + str(i + 1).zfill(3) + ".mrc"
        targets.append(tgt_params)

    if stageBefore is not None:
        WriteLog("NOTE: Returning to the stage position the script started at.")
        sem.MoveStageTo(*stageBefore)

    # Write tgts file

    # The maps and the targets file are the result of this script and are written first, because updating the Navigator
    # can fail for reasons that have nothing to do with this run: SerialEM refuses to read a Navigator file when any of
    # its items refers to a map file that cannot be found or opened (e.g. items of an earlier run whose maps were moved).

    WriteTargets(tgtsFilePath, targets)

    return {"groupID": groupID, "drawnMapID": drawnMapID, "userName": userName, "tgtsFilePath": tgtsFilePath,
            "targets": targets, "stageX": groupStageX, "stageY": groupStageY, "stageZ": stageZ,
            "viewImages": viewImages, "tgtImages": tgtImages}

# Add the maps of one group to the Navigator

# Called as soon as a group is prepared, so the Navigator reflects every finished group immediately. The items are NOT
# added by rewriting the whole Navigator file and reading it back in: SerialEM refuses to read a Navigator file when ANY of
# its items refers to a map file that cannot be found or opened, and that would keep the reference maps of this run out of
# the Navigator as well. The items are written to a separate file and merged instead, because the merge reads only that
# file, and the Navigator is then saved.

def NewNavID():
    # A MapID that no item of this run uses yet
    uniqueID = int(sem.GetUniqueNavID())
    while uniqueID in newNavIDs:
        uniqueID = int(sem.GetUniqueNavID())
    newNavIDs.append(uniqueID)
    return uniqueID

def AddGroupToNavigator(prep):
    drawnID = prep["drawnMapID"]
    stageZ = prep["stageZ"]
    targets = prep["targets"]
    viewImages = prep["viewImages"]
    tgtImages = prep["tgtImages"]
    userName = prep["userName"]
    groupID = prep["groupID"]

    if not onlyView:
        templatePrev = copy.deepcopy(navItems[prevID - 1])
        templatePrev.pop("RawStageXY", None)
        templatePrev.pop("SamePosId", None)

    templateView = copy.deepcopy(navItems[viewID - 1])
    templateView.pop("RawStageXY", None)
    templateView.pop("SamePosId", None)

    # Determine image dimensions for polygons

    if not onlyView:
        ptsDX_rec = np.array(np.array(templatePrev["PtsX"], dtype=float) - float(templatePrev["StageXYZ"][0]))
        ptsDY_rec = np.array(np.array(templatePrev["PtsY"], dtype=float) - float(templatePrev["StageXYZ"][1]))
    ptsDX_view = np.array(np.array(templateView["PtsX"], dtype=float) - float(templateView["StageXYZ"][0]))
    ptsDY_view = np.array(np.array(templateView["PtsY"], dtype=float) - float(templateView["StageXYZ"][1]))

    newItems = []
    for i, tgt in enumerate(targets):

        # Create view map first to get mapID
        viewItem = copy.deepcopy(templateView)
        viewItem["Item"] = "v" + str(i + 1).zfill(2)
        viewItem["StageXYZ"] = [tgt["stageX"], tgt["stageY"], stageZ]
        viewItem["PtsX"] = ptsDX_view + tgt["stageX"]
        viewItem["PtsY"] = ptsDY_view + tgt["stageY"]
        viewItem["MapFile"] = [os.path.join(curDir, tgt["viewfile"])]
        viewItem["Note"] = [tgt["viewfile"]]
        viewItem["MapBinning"] = [int(viewBinning * binFactor)]        # an integer key: a float such as 2.0 makes the whole item unreadable
        viewItem["MapMinMaxScale"] = [np.min(viewImages[i]), np.max(viewImages[i])]

        newViewID = NewNavID()

        viewItem["MapID"] = [newViewID]
        viewItem["RealignedID"] = [drawnID]
        viewItem["SamePosId"] = [newViewID]

        if not onlyView:
            # Create target map
            tgtItem = copy.deepcopy(templatePrev)
            tgtItem["Item"] = str(i + 1).zfill(3)
            tgtItem["StageXYZ"] = [tgt["stageX"], tgt["stageY"], stageZ]
            tgtItem["PtsX"] = ptsDX_rec + tgt["stageX"]
            tgtItem["PtsY"] = ptsDY_rec + tgt["stageY"]
            tgtItem["MapFile"] = [os.path.join(curDir, tgt["tgtfile"])]
            tgtItem["MapBinning"] = [int(recordBinning * binFactor)]    # an integer key, see above
            tgtItem["MapMinMaxScale"] = [np.min(tgtImages[i]), np.max(tgtImages[i])]

            tgtItem["MapID"] = [NewNavID()]
            tgtItem["RealignedID"] = [drawnID]
            tgtItem["SamePosId"] = [newViewID]

            if i == 0:
                tgtItem["Note"] = [userName + "_tgts.txt"]
                tgtItem["Acquire"] = [1 if markTarget1ForAcquisition else 0]
            else:
                tgtItem["Note"] = [tgt["tgtfile"]]
                tgtItem["Acquire"] = [0]

            newItems.append(tgtItem)
        else:
            if i == 0:
                viewItem["Note"] = [userName + "_tgts.txt"]
                viewItem["Acquire"] = [1 if markTarget1ForAcquisition else 0]
            else:
                viewItem["Note"] = [tgt["viewfile"]]
                viewItem["Acquire"] = [0]

        newItems.append(viewItem)

    newItemsFile = navFile + ".new"
    try:
        WriteNav(navHeader, newItems, newItemsFile)
        sem.MergeNavFile(newItemsFile)
        sem.SaveNavigator()
        WriteLog("NOTE: Group " + str(groupID) + ": " + str(len(newItems)) + " items were merged into the Navigator (backup in " + navFile + "~) and the Navigator file was saved.")
        navItems.extend(newItems)           # keep the parsed copy in step, so later lookups see the new items
        try:
            os.remove(newItemsFile)
        except Exception:
            pass
    except Exception as e:
        WriteLog("WARNING: Group " + str(groupID) + ": adding the maps to the Navigator failed: " + str(e))
        WriteLog("WARNING: The " + str(len(newItems)) + " new items are in " + newItemsFile + " and can be merged by hand with Navigator - Merge File.")
        WriteLog("WARNING: SerialEM does not read a Navigator file when one of its items refers to a map file that cannot be found or opened; this can be an item of an earlier run or one of the reference files written by this script.")
        try:
            WriteNav(navHeader, navItems, navFile)      # fallback: the previous way, all items in the whole file
            sem.ReadNavFile(navFile)
            WriteLog("NOTE: The whole Navigator file was written and read back in instead (fallback).")
        except Exception as e:
            WriteLog("WARNING: That failed as well: " + str(e))
        if not dummy:
            # find out whether the files written by this script are the problem, by reading one of them back with SerialEM
            checkBuffers = ["A"] if onlyView else ["A", "B"]
            checkFiles = [userName + "_tgt_001_view.mrc"] if onlyView else [userName + "_tgt_001_view.mrc", userName + "_tgt_001.mrc"]
            for checkFile, checkBuffer in zip(checkFiles, checkBuffers):
                try:
                    sem.OpenOldFile(os.path.join(curDir, checkFile))
                    sem.ReadFile(0, checkBuffer)
                    sem.CloseFile()
                    WriteLog("NOTE: Read-back check passed for " + checkFile + ".")
                except Exception as e:
                    WriteLog("ERROR: SerialEM cannot read back the file written by this script: " + checkFile + " (" + str(e) + ")")
                    WriteLog("ERROR: Navigator items that point to such a file cannot be loaded either; this is what is reported as 'items could not be read in from Navigator file'. Please report this message together with the file.")
                try:
                    sem.CloseFile()
                except Exception:
                    pass
        return False
    return True

def ClearGroupAcquire(groupID):
    # Clear the Acquire flags of the points of one group, right after that group has been prepared. The flag only selected
    # which groups the run prepares, so leaving it would make the next run prepare the same group again. The A flag put on
    # target 1's map is a new item of this group and is not cleared here.
    cleared = 0
    for index, item in enumerate(navItems, start=1):
        if "GroupID" not in item or int(item["GroupID"][0]) != groupID or not ItemAcquireFlag(item):
            continue
        try:
            sem.SetItemAcquire(index, 0)
            item["Acquire"] = ["0"]         # keep the parsed copy in step
            cleared += 1
        except Exception as e:
            WriteLog("WARNING: The Acquire flag of Navigator item " + str(index) + " could not be cleared (" + str(e) + "); clear it by hand.")
    if cleared > 0:
        WriteLog("NOTE: Group " + str(groupID) + ": cleared the Acquire flag of " + str(cleared) + " point(s).")

# Prepare every marked group

# The Navigator is updated as each group is finished, so the maps and targets of a group are in the Navigator (and saved to
# its file) before the next group is started, instead of all at the end of the run. The backup is made once, before the
# first change.

newNavIDs = []                  # every MapID handed out by this run, so no two items share one

try:
    shutil.copyfile(navFile, navFile + "~")
    WriteLog("NOTE: Backup of the Navigator file written to " + navFile + "~")
except Exception as e:
    WriteLog("WARNING: The backup of the Navigator file could not be written: " + str(e))

prepared = []
failed = []
usedRootNames = []
for groupNumber, (groupID, leaderIndex, leaderItem, drawnMapID, drawnIndex) in enumerate(markedGroups, start=1):
    WriteLog("")
    WriteLog("=== Preparing group " + str(groupID) + " (first point: Navigator item " + str(leaderIndex) + ", stage " + ItemStage(leaderItem) + ") ===")

    # The rootname is fixed by the settings: prefix plus the running number of the prepared groups, so that every group of
    # the run gets its own name without asking (a dialog per group cannot be answered in a batch anyway).

    userName = prefix + "_" + str(groupNumber).zfill(2)

    try:
        prep = PrepareGroup(groupID, drawnMapID, drawnIndex, navItems, curDir, userName, usedRootNames)
    except Exception as e:
        WriteLog("ERROR: Group " + str(groupID) + " could not be prepared: " + DescribeError(e))
        failed.append(groupID)
        continue

    prepared.append(prep)
    WriteLog("NOTE: Group " + str(groupID) + " prepared (" + str(len(prep["targets"])) + " target(s), " + prep["tgtsFilePath"] + ").")
    LogTargets(prep["targets"])

    # Add the maps of this group to the Navigator right away, and clear the A flags that selected it. Both happen per
    # group, so an interruption keeps the groups that are already done and the next run does not prepare them again.

    AddGroupToNavigator(prep)
    if clearAcquireWhenDone:
        ClearGroupAcquire(groupID)

if len(prepared) == 0:
    WriteLog("ERROR: No group could be prepared; nothing was written to the Navigator.")
    sem.Exit()

# Summary
# The targets of each group were already written to the log when that group was done (see LogTargets), so only the list of
# files and the counts are repeated here.

totalTargets = sum([len(prep["targets"]) for prep in prepared])
WriteLog("")
WriteLog("=== Summary ===")
for prep in prepared:
    WriteLog("NOTE: Group " + str(prep["groupID"]) + ": " + str(len(prep["targets"])) + " target(s) in " + prep["tgtsFilePath"])
if len(skippedGroups) > 0:
    WriteLog("WARNING: " + str(len(skippedGroups)) + " group(s) were not prepared because their first point is not marked: " + ", ".join([str(g) for g in skippedGroups]) + ".")
if len(failed) > 0:
    WriteLog("WARNING: " + str(len(failed)) + " group(s) could not be prepared: " + ", ".join([str(g) for g in failed]) + ". See the messages above.")

WriteLog("Target selection completed! " + str(totalTargets) + " targets in " + str(len(prepared)) + " group(s) were selected.")
