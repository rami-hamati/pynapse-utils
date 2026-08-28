# Pynapse Source #
# INCLUDES:
# + Left/Right/Both Lever FR1 (adapted from Autoshaping template, Sophia Robinson, update March/26)
# Adaptation: FR1 pellet task, non-retractable levers, 60s no-response
#             timeout -> 5s HouseLight-off punishment, 30 min session.
#             The active lever can be Left, Right, OR Both (Active_Lever = 2):
#             in Both mode L and R presses sum into one shared FR ratio and
#             there is no inactive lever (inactive logic is off).
#             Optional Habituation layer: non-contingent free pellets on a random
#             15-45s schedule, running in parallel with the FR requirement.
#
# HARDWARE MAP (must match Synapse rig exactly):
#   INPUT  : Left_Lever_Press, Right_Lever_Press
#   OUTPUT : Left_Cue, Right_Cue, HouseLight, Pellet_Disp
#
# CONTROLS (must match Synapse Controls tab Name field exactly):
#   Active_Lever      combo         0 = Left active, 1 = Right active, 2 = Both active
#   FR_Ratio          slider (1-50) active-lever presses required per pellet
#   Habituation       toggle switch ON = free-pellet layer active, OFF = FR1 only
#
# TIMERS (must match Synapse Timers tab Name field exactly):
#   Habit             Trigger mode, Repeats=1 (period is set dynamically in code)
#
# BEHAVIOUR SUMMARY:
#   - Session start -> HouseLight ON, 60s response window opens.
#   - Active lever press x FR_Ratio while HouseLight ON -> HouseLight OFF,
#     the cue of the lever that COMPLETED the ratio ON, 0.5s later 1 pellet
#     delivered, cue OFF, HouseLight ON, 60s window restarts.
#   - In Both mode (Active_Lever = 2) any mix of Left/Right presses counts
#     toward the same shared FR ratio; there is no inactive lever.
#   - No completed ratio within 60s -> HouseLight OFF for 5s (presses during
#     this only counted, no reward), then HouseLight ON, 60s window restarts.
#   - Inactive lever press (single-lever modes only): counted only, no
#     consequence, EXCEPT while Habituation is ON and waiting for a response -
#     then it triggers a 10s InactivePunish (HouseLight OFF; like Punish it has no
#     Habit handler so no free reward is dispensed; the active-lever FR
#     requirement still works). Another inactive press during those 10s
#     restarts the window. In Both mode this never fires (no inactive lever).
#   - If Habituation is ON: each time WaitPress starts, a random 15-45s timer
#     also starts. If it fires before the FR ratio is completed, a free pellet
#     is delivered (BOTH cues ON + HouseLight OFF together, 2s later pellet
#     drops, cues OFF, HouseLight ON). Whichever happens first (ratio completion
#     or the random timer) wins - the other is moot once WaitPress exits.
#   - Session ends after 30 minutes of elapsed time, OR after 100 pellets have
#     been delivered (Active + Habituation combined) - whichever comes first.
#
# ASSUMPTIONS (flag if incorrect):
#   1. Pellet_Disp TTL pulse = 0.5 s.
#   2. 60s no-response timer restarts every time HouseLight turns back ON
#      (after a reward OR after a punishment period), looping for the full session.
#   3. 30-min session length is enforced in Python via elapsed wall-clock time,
#      checked each time the task returns to the main waiting state (WaitPress).
#      If your Synapse Run panel also has its own session-duration field, set
#      that to >= 30 min or Off so it doesn't cut the session short first.
#   4. Left/Right presses that occur during the cue window or the ~0.5s
#      pellet pulse are not separately logged (mirrors how the original
#      Reward class did not track presses during pellet delivery).
#   5. The Habituation random timer only runs while HouseLight is ON and
#      waiting for a response (WaitPress). It does not run during Punish
#      (HouseLight OFF) - confirmed with user.
#

%gui qt
import os
import random
import time
from time import perf_counter
from PyQt5 import Qt, QtCore
from PyQt5.QtWidgets import QDialog, QPushButton, QLabel, QVBoxLayout, QGridLayout, QFileDialog, QTableWidget, QTableWidgetItem, QDesktopWidget

#creating a window to save behavioural data
class SaveDialog(QDialog):
    def __init__(self, parent = None):
        super().__init__()
        self.setWindowTitle('Box %d: Save Behavioural Data' % BOX_ID)
        self.resize(250, 100)
        self.setWindowFlags(QtCore.Qt.WindowStaysOnTopHint)
        self.label = QLabel("Save Data for Behaviour Box ID %d" % BOX_ID)
        self.layout = QVBoxLayout()
        self.btn = QPushButton('OK')
        self.btn.clicked.connect(self.btn_clicked)
        self.layout.addWidget(self.label)
        self.layout.addWidget(self.btn)
        self.setLayout(self.layout)

    def btn_clicked(self):
        name = QFileDialog.getSaveFileName(self, 'Box %d: Save File' % BOX_ID)
        if name[0] == '':
            self.close()
            return
        write_data_file(name[0] + '.txt')
        self.close()

#creating a window to monitor behaviour
class DataLog(QDialog):
    def __init__(self, parent = None):
        super().__init__()
        self.setWindowTitle('Box ID: %d' % BOX_ID)
        self.setWindowFlags(QtCore.Qt.WindowStaysOnTopHint | QtCore.Qt.WindowMinimizeButtonHint | QtCore.Qt.WindowCloseButtonHint)
        self.resize(370, 500)
        self.table = QTableWidget(self)
        self.table.setColumnCount(3)

        self.gridlayout = QGridLayout()
        self.gridlayout.addWidget(self.table, 1, 0)
        self.setLayout(self.gridlayout)

        self.table.horizontalHeader().setSectionResizeMode(Qt.QHeaderView.Stretch)

    def screen_location(self):
        ag = QDesktopWidget().availableGeometry()
        widget = self.geometry()
        x_loc = ag.width() - widget.width()*2
        y_loc = ag.height() - widget.height()*2.05
        self.move(x_loc, (y_loc + 100))

    #columns: Event Number | Time (s) | Event Type
    def write_table(self):
        n = p_Metric.EventNum.read()
        self.table.insertRow(0)
        self.table.setItem(0, 0, QTableWidgetItem(str(n)))
        self.table.setItem(0, 1, QTableWidgetItem(str(event_times[n-1])))
        self.table.setItem(0, 2, QTableWidgetItem(str(event_types[n-1])))

global datalog
global save

#######################################################
                ## PARAMETERS ##
#######################################################
REWARD_TYPE = 'Nicotine Vapour' # for the save file header
BOX_ID = 8                      # behaviour box identifier shown in window titles and save labels
SESSION_DURATION = 60 * 60      # total session length (s)
MAX_PELLETS = 100               # session also ends once this many pellets are delivered
NO_RESPONSE_TIMEOUT = 60        # s HouseLight stays ON waiting for a press
PUNISH_DURATION = 5             # s HouseLight stays OFF after a missed response
INACTIVE_PUNISH_DURATION = 10   # s HouseLight stays OFF (no free reward) after an inactive-lever press
POST_REWARD_TIMEOUT = 20        # s after a rewarded press: presses logged only, no reward delivery
PELLET_PULSE = 2                # s TTL pulse duration for Pellet_Disp
HAB_ITI_LOW = 20                # s minimum wait for a free (habituation) pellet
HAB_ITI_HIGH = 60               # s maximum wait for a free (habituation) pellet
HAB_CUE_DELAY = 2               # s between Cue ON and pellet delivery (free reward)
AUTOSAVE_DIR = os.path.join(os.path.expanduser('~'), 'Documents', 'vapour_training')  # folder every session is auto-saved into (Windows: C:\Users\<user>\Documents\pynapse_data)

def build_data_rows():
    # Shared by manual save (SaveDialog) and autosave. Reads current session state.
    return [
        ('Reward Type:,', [REWARD_TYPE]),
        ('Box ID:,', [BOX_ID]),
        ('Subject ID:,', [p_Control.Subject_ID.read()]),
        ('Date:,', [session_date]),
        ('Event Number:,', list(range(1, p_Metric.EventNum.read() + 1))),
        ('Event Time (s):, ', event_times),
        ('Event Type:, ', event_types),
        ('Active Lever:,', [active_lever_label()]),
        ('FR Ratio:,', [p_Control.FR_Ratio.read()]),
        ('Delay Duration:,', [p_Control.Delay_Duration.read()]),
        ('Habituation:,', ['ON' if p_Control.Habituation.read() == 1 else 'OFF']),
        ('Total Left Presses:,', [p_Metric.LeftPressCount.read()]),
        ('Total Right Presses:,', [p_Metric.RightPressCount.read()]),
        ('Total Rewards:,', [p_Metric.Rewards.read()]),
    ]

def write_data_file(filepath):
    # Write the current session data to filepath (creating parent folders as needed).
    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
    rows = build_data_rows()
    with open(filepath, 'w') as f:
        f.write('\n'.join(label + ','.join(map(str, values)) for label, values in rows))
    return filepath

def autosave_data():
    # Auto-save the session to AUTOSAVE_DIR with a Box/Subject/timestamp filename.
    subject = str(p_Control.Subject_ID.read()).strip() or 'NA'
    stamp = time.strftime('%Y%m%d_%H%M%S')
    filename = 'Box%d_%s_%s.txt' % (BOX_ID, subject, stamp)
    path = write_data_file(os.path.join(AUTOSAVE_DIR, filename))
    print('Autosaved data to:', path)
    return path

def log_event(evt_type):
    global session_start_time
    t = round(perf_counter() - session_start_time, 3)
    event_times.append(t)
    event_types.append(evt_type)
    p_Metric.EventNum.inc()
    datalog.write_table()

def active_lever_label():
    # 0 = Left, 1 = Right, 2 = Both (read directly from the Active_Lever GUI control)
    return {0: 'Left', 1: 'Right', 2: 'Both'}.get(p_Control.Active_Lever.read(), 'Unknown')

def is_active(side):
    # In Both mode (2) either lever is active; otherwise only the selected side.
    lever = p_Control.Active_Lever.read()
    if lever == 2:
        return True
    return (side == 'L' and lever == 0) or (side == 'R' and lever == 1)

def reward_cue():
    # Cue for the lever whose press completed the ratio.
    return p_Rig.Left_Cue if reward_cue_side == 'L' else p_Rig.Right_Cue

def count_press(side):
    if side == 'L':
        p_Metric.LeftPressCount.inc()
    else:
        p_Metric.RightPressCount.inc()

def handle_active_press(side):
    global ratio_press_count
    global reward_cue_side
    ratio_press_count += 1
    if ratio_press_count >= current_fr_ratio:
        reward_cue_side = side
        log_event('Active_Press_%s_Rewarded (%d/%d)' % (side, ratio_press_count, current_fr_ratio))
        p_State.switch(CueOn)
    else:
        log_event('Active_Press_%s_Ratio (%d/%d)' % (side, ratio_press_count, current_fr_ratio))

def handle_waitpress_press(side):
    count_press(side)
    if not is_active(side):
        log_event('Inactive_Press_%s' % side)
        # Habituation ON (single-lever modes only): an inactive press blocks the free
        # reward by dropping into InactivePunish for INACTIVE_PUNISH_DURATION.        if p_Control.Habituation.read() == 1:
        p_State.switch(InactivePunish)
        return
    handle_active_press(side)

def handle_inactive_punish_press(side):
    count_press(side)
    if is_active(side):
        # Active-lever FR requirement still works during the inactive-press punishment.
        handle_active_press(side)
    else:
        # Another inactive press restarts the 10s no-free-reward window.
        log_event('Inactive_Press_%s' % side)
        p_State.setTimeout(INACTIVE_PUNISH_DURATION, WaitPress)

class Always:    # StateID = 0
    def s_Mode_recprev():
        global datalog
        global save
        datalog = DataLog()
        datalog.setModal(False)
        save = SaveDialog()
        save.setModal(False)

    def s_Active_Lever_change(value):
        # combo: 0 = Left active, 1 = Right active, 2 = Both active
        print("Active lever: ", {0: 'Left', 1: 'Right', 2: 'Both'}.get(value, value))

    def s_FR_Ratio_change(value):
        # slider: range (1-50) is enforced by the Control's own Range setting in Synapse
        print("FR ratio: ", value)

    def s_Habituation_change(value):
        print("Habituation: ", 'ON' if value == 1 else 'OFF')

    def s_Mode_idle():
        p_Rig.HouseLight.turnOff()
        p_Rig.Left_Cue.turnOff()
        p_Rig.Right_Cue.turnOff()
        p_Rig.Pellet_Disp.turnOff()
        datalog.close()
        save.close()

    def s_Session_start():
        global event_times
        global event_types
        global session_start_time
        global session_date
        global ratio_press_count
        global current_fr_ratio
        global reward_source
        global reward_cue_side

        event_times = []
        event_types = []
        ratio_press_count = 0
        current_fr_ratio = p_Control.FR_Ratio.read()
        reward_source = 'Active'
        reward_cue_side = 'L'

        print("Active lever this session: ", active_lever_label())
        print("FR ratio this session: ", p_Control.FR_Ratio.read())
        print("Habituation this session: ", 'ON' if p_Control.Habituation.read() == 1 else 'OFF')

        p_Rig.HouseLight.turnOff()
        p_Rig.Left_Cue.turnOff()
        p_Rig.Right_Cue.turnOff()
        p_Rig.Pellet_Disp.turnOff()

        column_labels = ['Event #', 'Time (s)', 'Event Type']
        datalog.table.clear()
        datalog.table.setRowCount(0)
        datalog.table.setHorizontalHeaderLabels(column_labels)
        datalog.table.verticalHeader().setVisible(False)
        datalog.table.setColumnWidth(0, 20)
        datalog.screen_location()
        datalog.show()

        session_start_time = perf_counter()
        session_date = time.strftime('%Y-%m-%d %H:%M:%S')
        p_State.switch(WaitPress)

    def s_Session_stop():
        p_Rig.HouseLight.turnOff()
        p_Rig.Left_Cue.turnOff()
        p_Rig.Right_Cue.turnOff()
        p_Rig.Pellet_Disp.turnOff()
        autosave_data()
        save.show()
        print('Task Complete.')

        p_State.switch(Always)

#########################################################
                ## FR1 TASK ##
#########################################################

# Main waiting state: HouseLight ON, animal has NO_RESPONSE_TIMEOUT seconds to press.
class WaitPress:    # StateID = 100
    def s_State_enter():
        global ratio_press_count
        global current_fr_ratio
        elapsed = perf_counter() - session_start_time
        if elapsed >= SESSION_DURATION or p_Metric.Rewards.read() >= MAX_PELLETS:
            p_Session.stopSession()
            return
        ratio_press_count = 0
        current_fr_ratio = p_Control.FR_Ratio.read()
        p_Rig.HouseLight.turnOn()
        p_Rig.Left_Cue.turnOff()
        p_Rig.Right_Cue.turnOff()
        p_State.setTimeout(NO_RESPONSE_TIMEOUT, Punish)
        if p_Control.Habituation.read() == 1:
            p_Timer.Habit.setPeriod(random.uniform(HAB_ITI_LOW, HAB_ITI_HIGH))
            p_Timer.Habit.setRepeats(1)
            p_Timer.Habit.start()

    def s_Left_Lever_Press_rise():
        handle_waitpress_press('L')

    def s_Right_Lever_Press_rise():
        handle_waitpress_press('R')

    def s_Habit_tick(count):
        global reward_source
        reward_source = 'Habituation'
        log_event('Free_Reward_Due')
        p_State.switch(HabCueOn)

# Missed the 60s window: HouseLight off for PUNISH_DURATION, presses only counted.
class Punish:    # StateID = 110
    def s_State_enter():
        p_Rig.HouseLight.turnOff()
        p_State.setTimeout(PUNISH_DURATION, WaitPress)

    def s_Left_Lever_Press_rise():
        count_press('L')
        log_event('Press_During_Timeout_L')

    def s_Right_Lever_Press_rise():
        count_press('R')
        log_event('Press_During_Timeout_R')

# Inactive-lever press while Habituation is ON (single-lever modes only): block the
# free reward for INACTIVE_PUNISH_DURATION seconds. HouseLight is OFF and, like Punish,
# this state has no Habit tick handler, so any free reward that comes due is ignored;
# the active-lever FR requirement still works. On exit the session returns to WaitPress,
# which restarts a fresh random habituation timer. In Both mode this state is never
# entered (no inactive lever).
class InactivePunish:    # StateID = 115
    def s_State_enter():
        p_Rig.HouseLight.turnOff()
        p_State.setTimeout(INACTIVE_PUNISH_DURATION, WaitPress)

    def s_Left_Lever_Press_rise():
        handle_inactive_punish_press('L')

    def s_Right_Lever_Press_rise():
        handle_inactive_punish_press('R')

# Ratio completed: cue of the completing lever on for CUE_DELAY seconds before the pellet drops.
class CueOn:    # StateID = 120
    def s_State_enter():
        global reward_source
        reward_source = 'Active'
        p_Rig.HouseLight.turnOff()
        reward_cue().turnOn()
        p_State.setTimeout(p_Control.Delay_Duration.read(), PelletDrop)

    def s_Left_Lever_Press_rise():
        count_press('L')
        log_event('Press_During_Cue_L')

    def s_Right_Lever_Press_rise():
        count_press('R')
        log_event('Press_During_Cue_R')

# Habit timer fired before the ratio was completed: same houselight pattern as
# CueOn, but BOTH cues light and with the longer HAB_CUE_DELAY before the free pellet.
class HabCueOn:    # StateID = 125
    def s_State_enter():
        p_Rig.HouseLight.turnOff()
        p_Rig.Left_Cue.turnOn()
        p_Rig.Right_Cue.turnOn()
        p_State.setTimeout(HAB_CUE_DELAY, PelletDrop)

    def s_Left_Lever_Press_rise():
        count_press('L')
        log_event('Press_During_Cue_L')

    def s_Right_Lever_Press_rise():
        count_press('R')
        log_event('Press_During_Cue_R')

# Deliver the pellet: fire the TTL pulse then hand off to PelletOff.
# Uses a non-blocking setTimeout for the pulse width (never time.sleep, which would
# freeze the Pynapse processing loop and abort the task for longer pulses).
# Shared by both the active-lever reward path and the free-reward (Habituation) path.
class PelletDrop:    # StateID = 130
    def s_State_enter():
        p_Rig.Fire.turnOn()
        p_State.setTimeout(PELLET_PULSE, PelletOff)

# End the TTL pulse, close out the cue(s), and return HouseLight to ON.
class PelletOff:    # StateID = 135
    def s_State_enter():
        p_Rig.Fire.turnOff()
        p_Metric.Rewards.inc()
        log_event('Reward_Delivered_%s' % reward_source)
        p_Rig.Left_Cue.turnOff()
        p_Rig.Right_Cue.turnOff()
        p_Rig.HouseLight.turnOn()
# After an active-lever reward, lock out reward delivery for POST_REWARD_TIMEOUT
# seconds (presses are still logged). Free (Habituation) rewards return straight
# to WaitPress.
        if reward_source == 'Active':
            p_State.switch(RewardTimeout)
        else:
            p_State.switch(WaitPress)

# Post-reward lockout: HouseLight OFF and BOTH cue lights ON, but presses earn no FR
# credit and no reward for POST_REWARD_TIMEOUT seconds. Presses are counted and logged
# only. On expiry the task returns to WaitPress, which turns the cues off, brings the
# HouseLight back on, and opens a fresh response window.
class RewardTimeout:    # StateID = 140
    def s_State_enter():
        p_Rig.HouseLight.turnOff()
        p_Rig.Left_Cue.turnOn()
        p_Rig.Right_Cue.turnOn()
        p_State.setTimeout(POST_REWARD_TIMEOUT, WaitPress)

    def s_Left_Lever_Press_rise():
        count_press('L')
        log_event('Press_During_RewardTimeout_L')

    def s_Right_Lever_Press_rise():
        count_press('R')
        log_event('Press_During_RewardTimeout_R')
