# Pynapse Source #
# INCLUDES:
# + Left Lever FR1 (adapted from Autoshaping template, Sophia Robinson, update March/26)
# Adaptation: FR1 left-lever pellet task, non-retractable levers, 60s no-response
#             timeout -> 5s HouseLight-off punishment, 30 min session.
#             Optional Habituation layer: non-contingent free pellets on a random
#             15-45s schedule, running in parallel with the FR requirement.
#
# HARDWARE MAP (must match Synapse rig exactly):
#   INPUT  : Left_Lever_Press, Right_Lever_Press
#   OUTPUT : Left_Cue, Right_Cue, HouseLight, Pellet_Disp
#
# CONTROLS (must match Synapse Controls tab Name field exactly):
#   Active_Lever      combo         0 = Left is active/rewarded lever, 1 = Right
#   FR_Ratio          slider (1-50) active-lever presses required per pellet
#   Habituation       toggle switch ON = free-pellet layer active, OFF = FR1 only
#
# TIMERS (must match Synapse Timers tab Name field exactly):
#   Habit             Trigger mode, Repeats=1 (period is set dynamically in code)
#
# BEHAVIOUR SUMMARY:
#   - Session start -> HouseLight ON, 60s response window opens.
#   - Active lever press x FR_Ratio while HouseLight ON -> HouseLight OFF,
#     active Cue ON, 1s later 1 pellet delivered, Cue OFF, HouseLight ON,
#     60s window restarts.
#   - No completed ratio within 60s -> HouseLight OFF for 5s (presses during
#     this only counted, no reward), then HouseLight ON, 60s window restarts.
#   - Inactive lever press: counted only, no consequence, in any state.
#   - If Habituation is ON: each time WaitPress starts, a random 15-45s timer
#     also starts. If it fires before the FR ratio is completed, a free pellet
#     is delivered (Cue ON + HouseLight OFF together, 5s later pellet drops,
#     Cue OFF, HouseLight ON). Whichever happens first (ratio completion or
#     the random timer) wins - the other is simply moot once WaitPress exits.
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
import random
import time
from time import perf_counter
from PyQt5 import Qt, QtCore
from PyQt5.QtWidgets import QDialog, QPushButton, QLabel, QVBoxLayout, QGridLayout, QFileDialog, QTableWidget, QTableWidgetItem, QDesktopWidget

#creating a window to save behavioural data
class SaveDialog(QDialog):
    def __init__(self, parent = None):
        super().__init__()
        self.setWindowTitle('Box 1: Save Behavioural Data')
        self.resize(250, 100)
        self.setWindowFlags(QtCore.Qt.WindowStaysOnTopHint)
        self.label = QLabel("Save Data for Behaviour Box ID 1")
        self.layout = QVBoxLayout()
        self.btn = QPushButton('OK')
        self.btn.clicked.connect(self.btn_clicked)
        self.layout.addWidget(self.label)
        self.layout.addWidget(self.btn)
        self.setLayout(self.layout)

    def btn_clicked(self):
        name = QFileDialog.getSaveFileName(self, 'Box 1: Save File')
        if name[0] == '':
            self.close()
            return
        rows = [
            ('Event Number:,', list(range(1, p_Metric.EventNum.read() + 1))),
            ('Event Time (s):, ', event_times),
            ('Event Type:, ', event_types),
            ('Active Lever:,', ['Left' if p_Control.Active_Lever.read() == 0 else 'Right']),
            ('FR Ratio:,', [p_Control.FR_Ratio.read()]),
            ('Habituation:,', ['ON' if p_Control.Habituation.read() == 1 else 'OFF']),
            ('Total Left Presses:,', [p_Metric.LeftPressCount.read()]),
            ('Total Right Presses:,', [p_Metric.RightPressCount.read()]),
            ('Total Rewards:,', [p_Metric.Rewards.read()]),
        ]
        with open(name[0] + '.txt', 'w') as f:
            f.write('\n'.join(label + ','.join(map(str, values)) for label, values in rows))
        self.close()

#creating a window to monitor behaviour
class DataLog(QDialog):
    def __init__(self, parent = None):
        super().__init__()
        self.setWindowTitle('Box ID: 1')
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
SESSION_DURATION = 60 * 60      # total session length (s)
MAX_PELLETS = 100               # session also ends once this many pellets are delivered
NO_RESPONSE_TIMEOUT = 60        # s HouseLight stays ON waiting for a left press
PUNISH_DURATION = 5             # s HouseLight stays OFF after a missed response
CUE_DELAY = 0.5                 # s between Cue ON and pellet delivery (active-lever reward)
PELLET_PULSE = 0.5              # s TTL pulse duration for Pellet_Disp
HAB_ITI_LOW = 20                # s minimum wait for a free (habituation) pellet
HAB_ITI_HIGH = 60               # s maximum wait for a free (habituation) pellet
HAB_CUE_DELAY = 2               # s between Cue ON and pellet delivery (free reward)

def log_event(evt_type):
    global session_start_time
    t = round(perf_counter() - session_start_time, 3)
    event_times.append(t)
    event_types.append(evt_type)
    p_Metric.EventNum.inc()
    datalog.write_table()

def active_side():
    # 0 = Left active, 1 = Right active (read directly from the Active_Lever GUI control)
    return 'L' if p_Control.Active_Lever.read() == 0 else 'R'

def active_cue():
    return p_Rig.Left_Cue if active_side() == 'L' else p_Rig.Right_Cue

def count_press(side):
    if side == 'L':
        p_Metric.LeftPressCount.inc()
    else:
        p_Metric.RightPressCount.inc()

def handle_waitpress_press(side):
    global ratio_press_count
    count_press(side)
    if side != active_side():
        log_event('Inactive_Press_%s' % side)
        return
    ratio_press_count += 1
    if ratio_press_count >= current_fr_ratio:
        log_event('Active_Press_Rewarded (%d/%d)' % (ratio_press_count, current_fr_ratio))
        p_State.switch(CueOn)
    else:
        log_event('Active_Press_Ratio (%d/%d)' % (ratio_press_count, current_fr_ratio))

class Always:    # StateID = 0
    def s_Mode_recprev():
        global datalog
        global save
        datalog = DataLog()
        datalog.setModal(False)
        save = SaveDialog()
        save.setModal(False)

    def s_Active_Lever_change(value):
        # combo: 0 = Left is the active/rewarded lever, 1 = Right is
        print("Active lever: ", 'Left' if value == 0 else 'Right')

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
        global ratio_press_count
        global current_fr_ratio
        global reward_source

        event_times = []
        event_types = []
        ratio_press_count = 0
        current_fr_ratio = p_Control.FR_Ratio.read()
        reward_source = 'Active'

        print("Active lever this session: ", 'Left' if p_Control.Active_Lever.read() == 0 else 'Right')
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
        p_State.switch(WaitPress)

    def s_Session_stop():
        p_Rig.HouseLight.turnOff()
        p_Rig.Left_Cue.turnOff()
        p_Rig.Right_Cue.turnOff()
        p_Rig.Pellet_Disp.turnOff()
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

# Ratio completed: cue on for CUE_DELAY seconds before the pellet drops.
class CueOn:    # StateID = 120
    def s_State_enter():
        global reward_source
        reward_source = 'Active'
        p_Rig.HouseLight.turnOff()
        active_cue().turnOn()
        p_State.setTimeout(CUE_DELAY, PelletDrop)

    def s_Left_Lever_Press_rise():
        count_press('L')
        log_event('Press_During_Cue_L')

    def s_Right_Lever_Press_rise():
        count_press('R')
        log_event('Press_During_Cue_R')

# Habit timer fired before the ratio was completed: same cue/houselight
# pattern as CueOn, but with the longer HAB_CUE_DELAY before the free pellet.
class HabCueOn:    # StateID = 125
    def s_State_enter():
        p_Rig.HouseLight.turnOff()
        active_cue().turnOn()
        p_State.setTimeout(HAB_CUE_DELAY, PelletDrop)

    def s_Left_Lever_Press_rise():
        count_press('L')
        log_event('Press_During_Cue_L')

    def s_Right_Lever_Press_rise():
        count_press('R')
        log_event('Press_During_Cue_R')

# Deliver the pellet, close out the cue, and return HouseLight to ON.
# Shared by both the active-lever reward path and the free-reward (Habituation) path.
class PelletDrop:    # StateID = 130
    def s_State_enter():
        p_Rig.Pellet_Disp.turnOn()
        time.sleep(PELLET_PULSE)
        p_Rig.Pellet_Disp.turnOff()
        p_Metric.Rewards.inc()
        log_event('Reward_Delivered_%s' % reward_source)
        active_cue().turnOff()
        p_Rig.HouseLight.turnOn()
        p_State.switch(WaitPress)
