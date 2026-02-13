import React, { useMemo, useRef, useState, useEffect } from 'react';
import { StatusBar } from 'expo-status-bar';
import * as Haptics from 'expo-haptics';
import {
  Animated,
  Pressable,
  SafeAreaView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

// MVP decisions
const CUP_ML = 250; // internal storage uses ml; UI default uses cups
const DEFAULT_GOAL_CUPS = 8;

// Demo friends (replace with real data later)
const FRIENDS = [
  { id: 'gd', name: 'G', avatar: 'https://i.pravatar.cc/96?img=12' },
  { id: 'dm', name: 'D', avatar: 'https://i.pravatar.cc/96?img=32' },
  { id: 'aa', name: 'A', avatar: 'https://i.pravatar.cc/96?img=48' },
];

export default function App() {
  const goalMl = DEFAULT_GOAL_CUPS * CUP_ML;

  const [tab, setTab] = useState('home'); // 'home' | 'calendar' (stub)
  const [currentMl, setCurrentMl] = useState(0);

  const progress = useMemo(() => {
    if (goalMl <= 0) return 0;
    return Math.max(0, Math.min(1, currentMl / goalMl));
  }, [currentMl, goalMl]);

  const fillAnim = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    Animated.timing(fillAnim, {
      toValue: progress,
      duration: 320,
      useNativeDriver: false, // height interpolation
    }).start();
  }, [progress, fillAnim]);

  const currentCups = useMemo(() => currentMl / CUP_ML, [currentMl]);

  const onAdd = (deltaMl) => {
    setCurrentMl((v) => Math.max(0, v + deltaMl));
  };

  return (
    <SafeAreaView style={styles.screen}>
      <StatusBar style="dark" />

      {/* Top bar */}
      <View style={styles.topBar}>
        <Text style={styles.topTitle}>{tab === 'home' ? 'Today' : 'Calendar'}</Text>
        <View style={styles.topTabs}>
          <Pressable onPress={() => setTab('home')} style={[styles.topTab, tab === 'home' && styles.topTabActive]}>
            <Text style={[styles.topTabText, tab === 'home' && styles.topTabTextActive]}>Home</Text>
          </Pressable>
          <Pressable
            onPress={() => setTab('calendar')}
            style={[styles.topTab, tab === 'calendar' && styles.topTabActive]}
          >
            <Text style={[styles.topTabText, tab === 'calendar' && styles.topTabTextActive]}>Calendar</Text>
          </Pressable>
        </View>
      </View>

      {tab === 'home' ? (
        <>
          {/* Info line */}
          <View style={styles.infoLine}>
            <Text style={styles.infoPrimary}>
              {formatCups(currentCups)} / {DEFAULT_GOAL_CUPS} cups
            </Text>
            <Text style={styles.infoSecondary}>
              {currentMl} / {goalMl} ml
            </Text>
          </View>

          {/* Hero cup */}
          <View style={styles.hero}>
            <Cup progressAnim={fillAnim} friends={FRIENDS} />
          </View>

          {/* Bottom buttons */}
          <View style={styles.bottom}>
            <PrimaryButton label="+250" onPress={() => onAdd(250)} />
            <PrimaryButton label="+125" onPress={() => onAdd(125)} />
          </View>
        </>
      ) : (
        <View style={styles.calendarStub}>
          <Text style={styles.calendarStubTitle}>Calendar (stub)</Text>
          <Text style={styles.calendarStubText}>Next: 最近 7 天 / 月视图 + 点一天看详情</Text>
        </View>
      )}
    </SafeAreaView>
  );
}

function Cup({ progressAnim, friends }) {
  // Interpolate to height percentage inside the cup
  const fillHeight = progressAnim.interpolate({
    inputRange: [0, 1],
    outputRange: ['0%', '100%'],
  });

  // Friend "climb" positions: map to cup height with slight offsets
  const friendTops = (friends || []).map((_, i) =>
    progressAnim.interpolate({
      inputRange: [0, 1],
      // cupInner height is roughly cupOuter height - padding*2 (360 - 20)
      // We want avatars to climb upward: at 0 progress sit near bottom; at 1 near top.
      outputRange: [290 - i * 34, 26 + i * 22],
    })
  );

  return (
    <View style={styles.cupWrap}>
      {/* avatars climb on the OUTSIDE right wall */}
      <View style={styles.friendRail}>
        {(friends || []).map((f, idx) => (
          <Animated.View key={f.id} style={[styles.friendAvatarWrap, { top: friendTops[idx] }]}>
            <View style={styles.friendAvatar}>
              <Text style={styles.friendAvatarText}>{(f.name || '?').slice(0, 1)}</Text>
            </View>
          </Animated.View>
        ))}
      </View>

      <View style={styles.cupOuter}>
        <View style={styles.cupInner}>
          <Animated.View
            pointerEvents="none"
            style={[
              styles.cupFill,
              {
                height: fillHeight,
              },
            ]}
          />
        </View>
      </View>
      <View style={styles.cupBase} />
    </View>
  );
}

function PrimaryButton({ label, onPress }) {
  const handlePress = async () => {
    // lightweight "tick" like iOS buttons; safe to ignore failures
    try {
      await Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
    } catch {}
    onPress?.();
  };

  return (
    <Pressable
      onPress={handlePress}
      style={({ pressed }) => [
        styles.btn,
        pressed && { opacity: 0.7, transform: [{ scale: 0.98 }] },
      ]}
    >
      <Text style={styles.btnText}>{label}</Text>
    </Pressable>
  );
}

function formatCups(value) {
  // keep MVP clean: show integer if close; else one decimal
  const rounded1 = Math.round(value * 10) / 10;
  if (Math.abs(rounded1 - Math.round(rounded1)) < 1e-9) return String(Math.round(rounded1));
  return String(rounded1);
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: '#FFFFFF',
  },

  topBar: {
    paddingHorizontal: 20,
    paddingTop: 6,
    paddingBottom: 6,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  topTitle: {
    fontSize: 20,
    fontWeight: '600',
    color: '#111827',
  },
  topAction: {
    fontSize: 22,
    color: '#111827',
    opacity: 0.45,
  },

  topTabs: {
    flexDirection: 'row',
    gap: 8,
    alignItems: 'center',
  },
  topTab: {
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: 'rgba(17,24,39,0.10)',
    backgroundColor: '#FFFFFF',
  },
  topTabActive: {
    borderColor: 'rgba(17,24,39,0.16)',
    backgroundColor: 'rgba(17,24,39,0.04)',
  },
  topTabText: {
    fontSize: 12,
    fontWeight: '600',
    color: 'rgba(17,24,39,0.55)',
  },
  topTabTextActive: {
    color: '#111827',
  },

  infoLine: {
    paddingHorizontal: 20,
    paddingTop: 6,
    paddingBottom: 8,
  },
  infoPrimary: {
    fontSize: 14,
    fontWeight: '600',
    color: '#111827',
  },
  infoSecondary: {
    marginTop: 2,
    fontSize: 12,
    color: '#6B7280',
  },

  hero: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 20,
  },

  cupWrap: {
    alignItems: 'center',
    justifyContent: 'center',
  },
  friendRail: {
    position: 'absolute',
    right: -38,
    top: 10,
    width: 36,
    height: 360,
  },
  friendAvatarWrap: {
    position: 'absolute',
    right: 0,
  },
  friendAvatar: {
    width: 30,
    height: 30,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: 'rgba(17,24,39,0.14)',
    backgroundColor: '#FFFFFF',
    alignItems: 'center',
    justifyContent: 'center',
  },
  friendAvatarText: {
    fontSize: 12,
    fontWeight: '700',
    color: '#111827',
  },
  cupOuter: {
    width: 220,
    height: 360,
    borderRadius: 34,
    borderWidth: 1,
    borderColor: 'rgba(17,24,39,0.18)',
    backgroundColor: '#FFFFFF',
    padding: 10,
  },
  cupInner: {
    flex: 1,
    borderRadius: 26,
    overflow: 'hidden',
    backgroundColor: '#FFFFFF',
    borderWidth: 1,
    borderColor: 'rgba(17,24,39,0.06)',
    justifyContent: 'flex-end',
  },
  cupFill: {
    width: '100%',
    backgroundColor: '#7DD3FC', // light blue
  },
  cupBase: {
    marginTop: 14,
    width: 90,
    height: 8,
    borderRadius: 999,
    backgroundColor: 'rgba(17,24,39,0.06)',
  },

  calendarStub: {
    flex: 1,
    paddingHorizontal: 20,
    paddingTop: 20,
  },
  calendarStubTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: '#111827',
  },
  calendarStubText: {
    marginTop: 8,
    fontSize: 13,
    color: '#6B7280',
  },

  bottom: {
    paddingHorizontal: 20,
    paddingBottom: 18,
    flexDirection: 'row',
    gap: 12,
  },
  btn: {
    flex: 1,
    height: 52,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: 'rgba(17,24,39,0.12)',
    backgroundColor: '#FFFFFF',
    alignItems: 'center',
    justifyContent: 'center',
  },
  btnText: {
    fontSize: 16,
    fontWeight: '600',
    color: '#111827',
  },
});
