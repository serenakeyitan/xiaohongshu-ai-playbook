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

export default function App() {
  const goalMl = DEFAULT_GOAL_CUPS * CUP_ML;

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
        <Text style={styles.topTitle}>Today</Text>
        <Text style={styles.topAction}>⋯</Text>
      </View>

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
        <Cup progressAnim={fillAnim} />
      </View>

      {/* Bottom buttons */}
      <View style={styles.bottom}>
        <PrimaryButton label="+250" onPress={() => onAdd(250)} />
        <PrimaryButton label="+125" onPress={() => onAdd(125)} />
      </View>
    </SafeAreaView>
  );
}

function Cup({ progressAnim }) {
  // Interpolate to height percentage inside the cup
  const fillHeight = progressAnim.interpolate({
    inputRange: [0, 1],
    outputRange: ['0%', '100%'],
  });

  return (
    <View style={styles.cupWrap}>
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
